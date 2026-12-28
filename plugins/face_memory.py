"""
plugins/face_memory.py — Smart Multi-Person Face Observation, Deep Analysis & Memory.

Allows JARVIS to:
- enroll: deeply enroll ANY person (owner, family, friend, colleague, trusted, guest)
  using multi-pose, quality-gated sampling (18 samples for owner, 12 for others).
- scan: observe the webcam right now, analyze ALL visible faces simultaneously
  (identity, role, confidence, pose, quality, similarity margin, ambiguous warnings),
  and remember who was seen.
- watch / stop_watch: continuous background face observer that logs visits and
  greets/identifies recognized people without blocking the assistant.
- list: list all memorized faces with depth score, sample count, seen count & last seen.
- inspect: detailed biometric diagnostics for one person + anti-confusion warning
  if another enrolled person looks similar.
- update: rename or update a person's role/notes.
- forget: remove a person from face memory.
- history: view recent face observation events.
"""
from __future__ import annotations

import threading
import time

from core import face_memory as fm
from core import outcome, power_sense

PLUGIN = {
    "name": "face_memory",
    "description": (
        "Smart multi-person face observation, deep analysis, and memory. "
        "Deeply enroll the owner or any other person (family, friend, guest), "
        "scan and analyze all faces visible right now, watch continuously in the background, "
        "list/inspect/update/forget memorized faces, and check observation history."
    ),
    "tier": "core",
    "brief": "Deeply enroll, scan, analyze, watch, and memorize multiple faces.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "One of: enroll, scan, analyze, audit, compare, visitors, promote_visitor, "
                    "drift, privacy_status, watch, stop_watch, list, inspect, update, forget, history"
                ),
            },
            "other_name": {
                "type": "STRING",
                "description": "Second person's name (for action='compare').",
            },
            "visitor_id": {
                "type": "STRING",
                "description": "Visitor ID or label e.g. 'visitor_1' (for action='promote_visitor').",
            },
            "name": {
                "type": "STRING",
                "description": "Person's name (for enroll, inspect, update, forget).",
            },
            "new_name": {
                "type": "STRING",
                "description": "New name (for action='update').",
            },
            "role": {
                "type": "STRING",
                "description": "One of: owner, family, friend, colleague, trusted, guest.",
            },
            "notes": {
                "type": "STRING",
                "description": "Optional notes about the person (relationship, context, etc.).",
            },
            "samples": {
                "type": "INTEGER",
                "description": "Optional target sample count for deep enrollment (default 18 owner, 12 others).",
            },
            "limit": {
                "type": "INTEGER",
                "description": "Number of history entries to return (for action='history').",
            },
        },
        "required": ["action"],
    },
}

_STATE_LOCK = threading.Lock()
_ENROLLING = False
_WATCH_STOP = threading.Event()
_WATCH_THREAD: threading.Thread | None = None
_GREET_COOLDOWN_S = 180.0
_PRIVACY_SHIELD: dict = {"active": False, "reason": "", "updated_at": ""}


def _format_person_line(p: dict) -> str:
    poses = ", ".join(f"{k}:{v}" for k, v in (p.get("pose_counts") or {}).items()) or "none"
    last = p.get("last_seen") or "never"
    mode = p.get("enrollment_mode", "deep")
    return (
        f"- {p['name']} [{p['role'].upper()}] | Depth: {p['depth_score']}/100 ({mode}) | "
        f"Samples: {p['sample_count']} ({poses}) | Quality: {p['avg_quality']}/100 | "
        f"Seen: {p['seen_count']}x | Last: {last}"
    )


def _observer_loop(player=None) -> None:
    last_greeted: dict[str, float] = {}
    last_unknown_log = 0.0
    tracker = fm.FaceTracker(max_age_s=4.0, ema_alpha=0.35)
    try:
        cv2, det, rec = fm.load_models(score_threshold=fm.MATCH_MIN_DET_SCORE)
        source, is_cam_obj = fm.open_camera()
        if source is None:
            if player:
                player.write_log("Face Memory observer: could not open webcam.")
            return
        try:
            while not _WATCH_STOP.is_set():
                frame = fm.grab_frame(source, is_cam_obj)
                if frame is None:
                    if _WATCH_STOP.wait(1.5):
                        break
                    continue

                faces = fm.detect_and_extract_all(cv2, det, rec, frame, for_enroll=False, use_tta=True)
                good_faces = [f for f in faces if f.quality.ok]
                if good_faces:
                    people = fm.load_registry()["people"]
                    tracks = tracker.update(good_faces, people=people, strict=False)
                    owner_here = any(tr.status == "owner" for tr in tracks)
                    non_owner = [tr for tr in tracks if tr.status != "owner"]
                    with _STATE_LOCK:
                        if non_owner and not owner_here:
                            names_here = ", ".join(sorted({tr.name for tr in non_owner}))
                            _PRIVACY_SHIELD.update(
                                active=True,
                                reason=f"Non-owner present ({names_here}) without owner — hide sensitive info.",
                                updated_at=time.strftime("%Y-%m-%d %H:%M:%S"),
                            )
                        else:
                            _PRIVACY_SHIELD.update(
                                active=False,
                                reason="Owner present or area clear.",
                                updated_at=time.strftime("%Y-%m-%d %H:%M:%S"),
                            )
                    now = time.monotonic()
                    for tr in tracks:
                        if tr.status in ("owner", "known") and tr.person_id:
                            last = last_greeted.get(tr.person_id, 0.0)
                            if now - last >= _GREET_COOLDOWN_S:
                                last_greeted[tr.person_id] = now
                                drift = fm.record_seen(
                                    tr.person_id,
                                    tr.confidence_ema,
                                    pose=tr.pose_bucket,
                                    quality=tr.quality_score,
                                    event="watch_seen",
                                )
                                greeting = fm.welcome_greeting({"name": tr.name, "role": tr.role})
                                if player:
                                    try:
                                        msg = (
                                            f"Face Observer [Track #{tr.track_id}]: {greeting} "
                                            f"({tr.role}, conf {tr.confidence_ema:.2f}, pose {tr.pose_bucket}, Q:{tr.quality_score:.0f}/100)"
                                        )
                                        if drift.get("refresh_recommended"):
                                            msg += " | TIP: Confidence drifted — consider refreshing this face profile."
                                        player.write_log(msg)
                                    except Exception:
                                        pass
                        elif tr.status == "ambiguous":
                            if now - last_unknown_log >= 20.0:
                                last_unknown_log = now
                                fm.append_observation({
                                    "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                                    "event": "watch_ambiguous",
                                    "person_id": None,
                                    "name": "Ambiguous",
                                    "role": "unknown",
                                    "confidence": tr.confidence_ema,
                                    "note": f"Track #{tr.track_id} ambiguous match",
                                })
                                if player:
                                    try:
                                        player.write_log(f"Face Observer [Track #{tr.track_id}]: Ambiguous similar face.")
                                    except Exception:
                                        pass
                        else:
                            if now - last_unknown_log >= 30.0:
                                last_unknown_log = now
                                vis = fm.record_unknown_visitor(
                                    tr.smoothed_emb,
                                    pose=tr.pose_bucket,
                                    quality=tr.quality_score,
                                )
                                fm.append_observation({
                                    "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                                    "event": "watch_unknown",
                                    "person_id": vis["id"],
                                    "name": vis["label"],
                                    "role": "unknown",
                                    "confidence": tr.confidence_ema,
                                    "pose": tr.pose_bucket,
                                    "quality": tr.quality_score,
                                })
                                if player:
                                    try:
                                        tag = "returning " if vis["is_returning"] else "new "
                                        player.write_log(
                                            f"Face Observer [Track #{tr.track_id}]: Spotted {tag}{vis['label']} "
                                            f"(seen {vis['seen_count']}x, {vis['samples']} sample(s))."
                                        )
                                    except Exception:
                                        pass
                if _WATCH_STOP.wait(power_sense.scaled_interval(2.0)):
                    break
        finally:
            source.release()
    except Exception as exc:
        if player:
            try:
                player.write_log(f"Face Observer stopped: {exc}")
            except Exception:
                pass


def run(parameters: dict, player=None, session_memory=None) -> str:
    global _ENROLLING, _WATCH_THREAD
    try:
        params = parameters or {}
        action = str(params.get("action") or "list").strip().lower()

        if action == "list":
            people = fm.list_people()
            if not people:
                return "No faces are memorized yet. Use face_memory with action='enroll' to deeply scan someone."
            body = "\n".join(_format_person_line(p) for p in people)
            if player:
                try:
                    player.show_content(f"Memorized Faces ({len(people)})", body)
                except Exception:
                    pass
            names = ", ".join(f"{p['name']} ({p['role']}, depth {p['depth_score']:.0f}%)" for p in people)
            return f"Memorized {len(people)} face(s): {names}."

        if action == "inspect":
            target = str(params.get("name") or "").strip()
            p = fm.get_owner() if (not target or target.lower() == "owner") else fm.find_person(target)
            if not p:
                return outcome.failed("face_memory", f"no memorized face found for '{target or 'owner'}'")
            similar = fm.find_similar_people(p["id"])
            poses = ", ".join(f"{k}:{v}" for k, v in (p.get("pose_counts") or {}).items()) or "none"
            lines = [
                f"Name: {p['name']}",
                f"Role: {p['role']}",
                f"Enrollment Mode: {p.get('enrollment_mode', 'deep')}",
                f"Depth Score: {p.get('depth_score', 0)}/100",
                f"Samples: {p.get('sample_count', 0)} ({poses})",
                f"Avg Quality: {p.get('avg_quality', 0)}/100",
                f"Intra-Class Mean Cosine: {p.get('intra_mean_cos', 0):.3f} (std {p.get('intra_std_cos', 0):.3f}, min {p.get('intra_min_cos', 0):.3f})",
                f"Seen Count: {p.get('seen_count', 0)}",
                f"Last Seen: {p.get('last_seen') or 'never'} (conf {p.get('last_confidence', 0):.2f})",
                f"Notes: {p.get('notes') or 'none'}",
            ]
            if similar:
                lines.append("\nAnti-Confusion Similarity Warnings:")
                for w in similar:
                    lines.append(f"  - Close to {w['name']} ({w['role']}): similarity {w['similarity']:.3f}")
            else:
                lines.append("\nAnti-Confusion Check: Distinct from all other memorized faces.")
            if player:
                try:
                    player.show_content(f"Face Profile — {p['name']}", "\n".join(lines))
                except Exception:
                    pass
            return (
                f"{p['name']} ({p['role']}): depth {p.get('depth_score', 0)}/100, "
                f"{p.get('sample_count', 0)} samples, {len(similar)} similar-face warning(s)."
            )

        if action == "update":
            target = str(params.get("name") or "").strip()
            if not target:
                return outcome.failed("face_memory", "name is required to update a face profile")
            updated = fm.update_person_meta(
                target,
                name=params.get("new_name"),
                role=params.get("role"),
                notes=params.get("notes"),
            )
            if not updated:
                return outcome.failed("face_memory", f"person '{target}' not found")
            return f"Updated face profile: {updated['name']} ({updated['role']})."

        if action == "forget":
            target = str(params.get("name") or "").strip()
            if not target:
                return outcome.failed("face_memory", "name is required to forget a face")
            removed = fm.delete_person(target)
            if not removed:
                return outcome.failed("face_memory", f"person '{target}' not found in face memory")
            return f"Forgot face profile for {removed}."

        if action == "history":
            limit = max(1, min(50, int(params.get("limit") or 15)))
            entries = fm.recent_observations(limit=limit)
            if not entries:
                return "No face observations recorded yet."
            lines = [
                f"{e.get('ts', '')} | {e.get('event', '')} | {e.get('name', 'Unknown')} "
                f"({e.get('role', '')}) | conf {e.get('confidence', 0):.2f} | pose {e.get('pose', '-')}"
                for e in entries
            ]
            if player:
                try:
                    player.show_content(f"Recent Face Observations ({len(entries)})", "\n".join(lines))
                except Exception:
                    pass
            return f"Loaded {len(entries)} recent face observations. Latest: {entries[0].get('name', 'Unknown')} at {entries[0].get('ts', '')}."

        if action == "enroll":
            with _STATE_LOCK:
                if _ENROLLING:
                    return outcome.done("face_memory", action="enroll", already_running=True)
                _ENROLLING = True

            role = str(params.get("role") or "guest").strip().lower()
            name = str(params.get("name") or "").strip()
            if not name and role == "owner":
                existing_owner = fm.get_owner()
                name = (existing_owner.get("name") if existing_owner else "") or "Owner"
            if not name:
                with _STATE_LOCK:
                    _ENROLLING = False
                return outcome.failed("face_memory", "please provide the person's name to enroll")
            notes = str(params.get("notes") or "").strip()
            target_samples = params.get("samples")

            def _do_enroll() -> None:
                global _ENROLLING
                coach_state = {"last_pose": "", "last_speak_ts": 0.0}
                try:
                    from core import follow_through as _ft, inputlock

                    def _progress(msg: str, meta: dict) -> None:
                        if player:
                            try:
                                player.write_log(f"Face Memory: {msg}")
                            except Exception:
                                pass
                        # Speak live guided pose cues out loud so Ayush never has to stare at the log!
                        target_pose = str((meta or {}).get("target_pose") or "").strip().lower()
                        captured = int((meta or {}).get("captured") or 0)
                        goal_n = int((meta or {}).get("goal") or fm.OWNER_TARGET_SAMPLES)
                        now = time.monotonic()
                        pose_changed = bool(target_pose and target_pose != coach_state["last_pose"])
                        if target_pose and captured < goal_n and (pose_changed or (now - coach_state["last_speak_ts"]) >= 7.5):
                            coach_state["last_pose"] = target_pose
                            coach_state["last_speak_ts"] = now
                            try:
                                cue = _ft.spoken_pose_cue(target_pose, captured=captured, goal=goal_n)
                                inputlock.speak(
                                    f"[ENROLL COACH — speak this short guidance line immediately]: {cue}"
                                )
                            except Exception:
                                pass

                    ok, info = fm.run_deep_enrollment(
                        name=name,
                        role=role,
                        notes=notes,
                        target_samples=int(target_samples) if target_samples else None,
                        on_progress=_progress,
                    )
                    if ok:
                        poses_txt = ", ".join(f"{k}:{v}" for k, v in (info.get("pose_counts") or {}).items())
                        msg = (
                            f"Deep Enrollment Complete — {info['name']} [{info['role'].upper()}]\n"
                            f"Samples: {info['sample_count']} ({poses_txt})\n"
                            f"Depth Score: {info['depth_score']}/100\n"
                            f"Avg Quality: {info['avg_quality']}/100\n"
                            f"Consistency: {info['intra_mean_cos']:.3f}\n"
                        )
                        if info.get("similar_warnings"):
                            w = ", ".join(f"{x['name']} ({x['similarity']:.2f})" for x in info["similar_warnings"])
                            msg += f"\nWarning: Similar to {w}. Strict margin guard is active.\n"
                        if player:
                            try:
                                player.write_log(
                                    f"Face Memory: Deeply enrolled {info['name']} ({info['role']}) — "
                                    f"{info['sample_count']} samples, depth {info['depth_score']}/100."
                                )
                                player.show_content(f"Face Enrolled — {info['name']}", msg)
                            except Exception:
                                pass
                        # Announce completion live so JARVIS knows it is DONE (never says 'still running'!)
                        try:
                            inputlock.speak(
                                f"[ENROLL COMPLETE — tell the owner right now]: "
                                f"Haan {info['name']}, enrollment complete ho gaya! "
                                f"{info['sample_count']} samples saved as {info['role']}, "
                                f"depth score {info['depth_score']} out of 100."
                            )
                        except Exception:
                            pass
                    else:
                        err_txt = str(info.get("error", "unknown"))
                        try:
                            inputlock.speak(
                                f"[ENROLL FAILED — tell the owner right now]: Face enrollment complete nahi hua: {err_txt}"
                            )
                        except Exception:
                            pass
                        if player:
                            try:
                                player.write_log(f"Face Memory enroll failed: {err_txt}")
                            except Exception:
                                pass
                except Exception as exc:
                    if player:
                        try:
                            player.write_log(f"Face Memory enroll error: {exc}")
                        except Exception:
                            pass
                finally:
                    with _STATE_LOCK:
                        _ENROLLING = False

            threading.Thread(target=_do_enroll, daemon=True, name="face-mem-enroll").start()
            goal = int(target_samples) if target_samples else (
                fm.OWNER_TARGET_SAMPLES if role == "owner" else fm.PERSON_TARGET_SAMPLES
            )
            return outcome.started(
                "face_memory",
                action="enroll",
                name=name,
                role=role,
                target_samples=goal,
                message=(
                    f"Deep multi-pose face scan started for {name} ({role}, {goal} samples). "
                    "I will guide you out loud for each angle: straight, left, right, up, and down."
                ),
            )

        if action == "compare":
            a = str(params.get("name") or "owner").strip()
            b = str(params.get("other_name") or "").strip()
            if not b:
                return outcome.failed("face_memory", "other_name is required to compare two faces")
            rep = fm.compare_people(a, b)
            if not rep:
                return outcome.failed("face_memory", f"could not find both '{a}' and '{b}' in face memory")
            body = (
                f"Face Comparison: {rep['person_a']} vs {rep['person_b']}\n"
                f"Risk Verdict: {rep['risk']}\n"
                f"Centroid Similarity: {rep['centroid_similarity']:.4f}\n"
                f"Max Sub-Cluster Overlap: {rep['max_sub_cluster_overlap']:.4f}\n"
                f"L2 Distance: {rep['l2_distance']:.4f}\n"
                f"Geometry Similarity: {rep['geometry_similarity']:.4f}\n"
                f"Recommended Margin: {rep['recommended_margin']:.2f}\n"
            )
            if player:
                try:
                    player.show_content(f"Compare: {rep['person_a']} vs {rep['person_b']}", body)
                except Exception:
                    pass
            return (
                f"{rep['person_a']} vs {rep['person_b']}: {rep['risk']} "
                f"(similarity {rep['centroid_similarity']:.2f}, L2 {rep['l2_distance']:.2f})."
            )

        if action == "visitors":
            vis = fm.list_unknown_visitors()
            if not vis:
                return "No unknown visitors clustered yet."
            lines = [
                f"- {v['label']} ({v['id']}) | Seen: {v['seen_count']}x | Samples: {v['samples']} | Last: {v['last_seen']}"
                for v in vis
            ]
            if player:
                try:
                    player.show_content(f"Clustered Unknown Visitors ({len(vis)})", "\n".join(lines))
                except Exception:
                    pass
            return f"{len(vis)} unknown visitor(s) remembered: " + ", ".join(f"{v['label']} ({v['seen_count']}x)" for v in vis) + "."

        if action == "promote_visitor":
            vid = str(params.get("visitor_id") or "").strip()
            name = str(params.get("name") or "").strip()
            role = str(params.get("role") or "friend").strip().lower()
            notes = str(params.get("notes") or "").strip()
            if not vid or not name:
                return outcome.failed("face_memory", "visitor_id and name are required to promote a visitor")
            prof = fm.promote_unknown_visitor(vid, name=name, role=role, notes=notes)
            if not prof:
                return outcome.failed("face_memory", f"visitor '{vid}' not found")
            return f"Promoted {vid} to memorized profile '{prof['name']}' ({prof['role']}, {prof['sample_count']} sample(s))."

        if action == "drift":
            target = str(params.get("name") or "owner").strip()
            info = fm.check_profile_drift(target)
            if not info.get("found"):
                return outcome.failed("face_memory", f"no profile found for '{target}'")
            return outcome.done("face_memory", action="drift", **info)

        if action == "privacy_status":
            with _STATE_LOCK:
                st = dict(_PRIVACY_SHIELD)
            return outcome.done("face_memory", action="privacy_status", **st)

        if action == "audit":
            report = fm.biometric_audit()
            lines = [
                f"Biometric Security Health: {report['health_score']}/100",
                f"Total Memorized People: {report['total_people']}",
                f"Owner Deep-Ready: {'YES' if report['owner_ready'] else 'NO'}",
            ]
            if report["close_pairs"]:
                lines.append("\nLookalike / Close Pairs:")
                for cp in report["close_pairs"]:
                    lines.append(f"  - {cp['pair']} | sim {cp['similarity']:.3f} | risk {cp['risk']}")
            if report["weak_profiles"]:
                lines.append("\nProfiles Needing Deeper Scan:")
                for wp in report["weak_profiles"]:
                    lines.append(f"  - {wp['name']} ({wp['role']}) | depth {wp['depth_score']:.0f}/100 | {wp['mode']}")
            lines.append("\nRecommendations:")
            for r in report["recommendations"]:
                lines.append(f"  - {r}")
            if player:
                try:
                    player.show_content("Biometric Security Audit", "\n".join(lines))
                except Exception:
                    pass
            return (
                f"Biometric health is {report['health_score']}/100 across {report['total_people']} face(s). "
                f"{len(report['close_pairs'])} lookalike pair(s), {len(report['weak_profiles'])} weak profile(s)."
            )

        if action == "analyze":
            cv2, det, rec = fm.load_models(score_threshold=fm.MATCH_MIN_DET_SCORE)
            source, is_cam_obj = fm.open_camera()
            if source is None:
                return outcome.failed("face_memory", "could not open webcam")
            try:
                frame = None
                for _ in range(4):
                    f = fm.grab_frame(source, is_cam_obj)
                    if f is not None:
                        frame = f
                    time.sleep(0.08)
                if frame is None:
                    return outcome.failed("face_memory", "no frame captured from webcam")
                faces = fm.detect_and_extract_all(cv2, det, rec, frame, for_enroll=False, use_tta=True)
                people = fm.load_registry()["people"]
                local_parts = []
                for idx, face in enumerate(faces, start=1):
                    res = fm.match_face(
                        face.embedding,
                        pose_bucket=face.quality.pose_bucket,
                        strict=False,
                        query_geometry=face.quality.geometry,
                        people=people,
                    )
                    local_parts.append(
                        f"Face #{idx}: {res.name} [{res.status.upper()}/{res.role}] "
                        f"comb:{res.combined_score:.2f} sub:{res.sub_centroid_cos:.2f} "
                        f"geo:{res.geo_sim:.2f} pose:{face.quality.pose_bucket} Q:{face.quality.quality_score:.0f}"
                    )
                known_summary = "; ".join(local_parts) if local_parts else "no faces detected locally"

                def _deep_ai_bg(img_copy, local_txt):
                    ai = fm.describe_face_scene_with_ai(cv2, img_copy, local_txt)
                    body = f"LOCAL 6-SIGNAL BIOMETRICS:\n{local_txt}\n"
                    if ai:
                        body += (
                            "\nAI VISUAL OBSERVATION:\n"
                            f"  Summary: {ai.get('summary', '')}\n"
                            f"  Expression: {ai.get('expression', '')}\n"
                            f"  Accessories: {ai.get('accessories', '')}\n"
                            f"  Lighting: {ai.get('lighting', '')}\n"
                            f"  Attention: {ai.get('attention', '')}\n"
                            f"  Notes: {ai.get('notes', '')}\n"
                        )
                    else:
                        body += "\nAI Visual Observation unavailable (offline/rate-limited) — local biometrics complete.\n"
                    if player:
                        try:
                            player.show_content("Deep Face & Scene Analysis", body)
                            player.write_log("Face Memory: Deep AI + Biometric analysis ready.")
                        except Exception:
                            pass

                threading.Thread(
                    target=_deep_ai_bg,
                    args=(frame.copy(), known_summary),
                    daemon=True,
                    name="face-ai-analyze",
                ).start()
                return f"Local analysis complete ({len(faces)} face(s)): {known_summary}. Running deep AI observation now."
            finally:
                source.release()

        if action == "scan":
            cv2, det, rec = fm.load_models(score_threshold=fm.MATCH_MIN_DET_SCORE)
            source, is_cam_obj = fm.open_camera()
            if source is None:
                return outcome.failed("face_memory", "could not open webcam")
            try:
                frame = None
                for _ in range(4):
                    f = fm.grab_frame(source, is_cam_obj)
                    if f is not None:
                        frame = f
                    time.sleep(0.08)
                if frame is None:
                    return outcome.failed("face_memory", "no frame captured from webcam")

                faces = fm.detect_and_extract_all(cv2, det, rec, frame, for_enroll=False)
                if not faces:
                    return "No face visible in front of the camera right now."

                people = fm.load_registry()["people"]
                report_lines = []
                spoken = []
                for idx, face in enumerate(faces, start=1):
                    q = face.quality
                    res = fm.match_face(
                        face.embedding,
                        pose_bucket=q.pose_bucket,
                        strict=False,
                        query_geometry=q.geometry,
                        people=people,
                    )
                    if res.status in ("owner", "known") and res.person_id:
                        fm.record_seen(res.person_id, res.combined_score, pose=q.pose_bucket, quality=q.quality_score, event="scan")
                    else:
                        fm.append_observation({
                            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                            "event": f"scan_{res.status}",
                            "person_id": None,
                            "name": res.name,
                            "role": res.role,
                            "confidence": res.combined_score,
                            "pose": q.pose_bucket,
                            "quality": q.quality_score,
                            "note": res.reason,
                        })

                    report_lines.append(
                        f"Face #{idx}: {res.name} [{res.status.upper()} / {res.role}]\n"
                        f"  Combined: {res.combined_score:.3f} | Centroid: {res.centroid_cos:.3f} | "
                        f"SubCluster: {res.sub_centroid_cos:.3f} | Pose({q.pose_bucket}): {res.pose_cos:.3f}\n"
                        f"  TopK: {res.topk_cos:.3f} | L2: {res.l2:.3f} | GeoSim: {res.geo_sim:.3f}\n"
                        f"  Margin vs 2nd: {res.margin:.3f}"
                        + (f" ({res.runner_up_name}: {res.runner_up_score:.3f})" if res.runner_up_name else "")
                        + f"\n  Quality: {q.quality_score:.0f}/100 | Sharpness: {q.sharpness} | "
                        f"Light: {q.brightness:.0f} | Angles(Y/P/R): {q.yaw}/{q.pitch}/{q.roll}"
                    )
                    if res.status in ("owner", "known"):
                        spoken.append(f"{res.name} ({res.role}, {int(res.combined_score * 100)}%)")
                    elif res.status == "ambiguous":
                        spoken.append(f"ambiguous face near {res.runner_up_name}")
                    else:
                        spoken.append("unknown person")

                if player:
                    try:
                        player.show_content(f"Face Scan Analysis ({len(faces)} face(s))", "\n\n".join(report_lines))
                    except Exception:
                        pass
                return f"Analyzed {len(faces)} face(s): " + ", ".join(spoken) + "."
            finally:
                source.release()

        if action == "watch":
            with _STATE_LOCK:
                if _WATCH_THREAD is not None and _WATCH_THREAD.is_alive():
                    return "Continuous face observer is already running."
                _WATCH_STOP.clear()
                _WATCH_THREAD = threading.Thread(target=_observer_loop, args=(player,), daemon=True, name="face-observer")
                _WATCH_THREAD.start()
            return "Continuous face observer started. I will analyze and remember who appears in front of the camera."

        if action == "stop_watch":
            _WATCH_STOP.set()
            return "Continuous face observer stopped."

        return outcome.failed("face_memory", f"unknown action '{action}'")
    except Exception as e:
        return outcome.failed("face_memory", f"Face Memory error: {e}")
