from pathlib import Path
import re, base64
root=Path(__file__).resolve().parent
def content(filename):
    return (root / filename).read_text(encoding="utf-8").rstrip()
def build():
    html=content("index.html")
    mark=base64.b64encode((root/"mark.svg").read_bytes()).decode()
    html=html.replace("mark.svg","data:image/svg+xml;base64,"+mark)
    html=html.replace('<link rel="stylesheet" href="style.css">',"<style>\n"+content("style.css")+"\n</style>")
    scripts=re.findall(r'<script defer src="(.+?)"></script>',html)
    html=re.sub(r'<script defer src=".+?"></script>\s*',"",html)
    js="\n".join("<script>\n"+content(f)+"\n</script>" for f in scripts)
    credits=content("NOTICE.txt")+"\n"+content("Apache-2.0.txt")
    html=html.replace("</body>",js+'\n<script type="text/plain" id="licenses">'+credits+'</script>\n</body>')
    (root/"AuraOS.html").write_bytes((html+"\n").encode("utf-8"))
if __name__=="__main__":
    build()
