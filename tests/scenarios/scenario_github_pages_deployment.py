"""Checks static deployment paths for GitHub Pages project sites and Render API."""
from pathlib import Path
import json
import yaml

ROOT = Path(__file__).resolve().parents[2]
index = (ROOT / "index.html").read_text(encoding="utf-8")
admin = (ROOT / "admin.html").read_text(encoding="utf-8")
worker = (ROOT / "sw.js").read_text(encoding="utf-8")
manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
config = (ROOT / "broute-config.js").read_text(encoding="utf-8")
render = yaml.safe_load((ROOT / "render.yaml").read_text(encoding="utf-8"))

assert '<link rel="manifest" href="./manifest.json">' in index
assert "location.href='./admin.html'" in index
assert "location.href=`${API}/auth/naver/start?return_to=${next}`" in index
assert "location.href=`${API}/auth/microsoft/start?return_to=${next}`" in index
assert "navigator.serviceWorker.register('./sw.js')" in index
assert '<a class="btn" href="./">사이트로 돌아가기</a>' in admin
assert manifest["start_url"] == "./" and manifest["scope"] == "./"
assert manifest["icons"][0]["src"] == "./icon.svg"
assert "self.registration.scope" in worker and "new URL('./', SCOPE_URL)" in worker
assert "broute-shell-2-0-beta-2-pages-render-fix-1" in worker
assert "apiBaseUrl" in config
assert "DATA_GO_KR_SERVICE_KEY" not in config and "KAKAO_REST_API_KEY" not in config

services = render.get("services", [])
assert len(services) == 1
service = services[0]
assert service["type"] == "web" and service["runtime"] == "docker"
assert service["plan"] == "free" and service["region"] == "singapore"
assert service["dockerfilePath"] == "./Dockerfile"
assert service["healthCheckPath"] == "/api/health"
env = {item["key"]: item for item in service["envVars"]}
assert env["APP_ORIGIN"]["value"] == "https://hangunwoo2013.github.io"
assert env["APP_ALLOWED_ORIGINS"]["value"] == "https://hangunwoo2013.github.io"
assert env["SESSION_COOKIE_SAMESITE"]["value"] == "none"
assert env["DATABASE_URL"]["sync"] is False
assert env["SESSION_SECRET"]["generateValue"] is True
assert env["DATA_GO_KR_SERVICE_KEY"]["sync"] is False

print("PASS: GitHub Pages subpath links, external API OAuth redirects, PWA paths, Render Blueprint and server-only secrets")
