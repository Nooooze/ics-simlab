#!/usr/bin/env python3
"""
tbconfig.py - ThingsBoard "configuration as code".

Subcommands
  bootstrap   Create tenant, tenant admin, customer and customer users on a fresh instance.
              Safe to run repeatedly: existing things are skipped, passwords are never changed.
  export      Save the tenant's dashboards and device profiles as JSON files in the repository
              (dashboards/*.json, device-profiles/*.json), cleaned for readable Git diffs.
  import      Load those JSON files into a ThingsBoard instance (create or update by title/name)
              and, if configured, give the customer access to the imported dashboards.

Settings:  config/thingsboard.yaml   (no secrets)
Secrets:   environment variables or the local .env file (see .env.example)

Typical workflow
  fresh instance:   python scripts/tbconfig.py bootstrap && python scripts/tbconfig.py import
  after your work:  python scripts/tbconfig.py export  ->  git add / commit / push
  teammate:         git pull  ->  python scripts/tbconfig.py import
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent

# Fields that are instance-specific or change on every save; removed so that
# exported files are stable in Git and can be imported on another instance.
DASHBOARD_STRIP = {"id", "createdTime", "tenantId", "assignedCustomers", "externalId",
                   "version", "resources", "name"}
PROFILE_STRIP = {"id", "createdTime", "tenantId", "defaultRuleChainId", "defaultDashboardId",
                 "defaultEdgeRuleChainId", "firmwareId", "softwareId", "externalId", "version",
                 "default"}


class ApiError(Exception):
    pass


# ----------------------------------------------------------------------------- helpers
def load_dotenv(path: Path) -> None:
    """Minimal .env reader (KEY=VALUE per line). Real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def secret(env_name: str) -> str:
    value = os.environ.get(env_name)
    if not value:
        raise ApiError(f"Environment variable {env_name} is not set (see .env.example).")
    return value


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "unnamed"


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def entity_id(entity: dict) -> str:
    return entity["id"]["id"]


# ----------------------------------------------------------------------------- API client
class TB:
    def __init__(self, url: str):
        self.url = url.rstrip("/")
        self.http = requests.Session()

    def login(self, email: str, password: str) -> None:
        try:
            r = self.http.post(f"{self.url}/api/auth/login",
                               json={"username": email, "password": password}, timeout=30)
        except requests.ConnectionError:
            raise ApiError(f"Cannot reach ThingsBoard at {self.url}. Is it running? (docker compose ps)")
        if r.status_code in (401, 403):
            raise ApiError(f"Login failed for {email}: wrong password, or the account does not exist yet.")
        r.raise_for_status()
        self.http.headers["X-Authorization"] = f"Bearer {r.json()['token']}"

    def request(self, method: str, path: str, **kwargs):
        r = self.http.request(method, self.url + path, timeout=60, **kwargs)
        if not r.ok:
            raise ApiError(f"{method} {path} -> HTTP {r.status_code}: {r.text[:300]}")
        if not r.content:
            return None
        try:
            return r.json()
        except ValueError:
            return r.text

    def get(self, path: str, **params):
        return self.request("GET", path, params=params or None)

    def post(self, path: str, body=None, **params):
        return self.request("POST", path, json=body, params=params or None)

    def pages(self, path: str, **params):
        """Iterate over all items of a paginated list endpoint."""
        page = 0
        while True:
            data = self.get(path, pageSize=100, page=page, **params)
            yield from data["data"]
            if not data.get("hasNext"):
                break
            page += 1


# ----------------------------------------------------------------------------- bootstrap
def ensure_user(tb: TB, list_path: str, email: str, extra: dict, password: str, label: str) -> dict:
    for user in tb.pages(list_path):
        if user["email"].lower() == email.lower():
            print(f"  = {label} {email} already exists")
            return user
    body = {"email": email, **extra}
    user = tb.post("/api/user", body, sendActivationMail="false")
    link = tb.get(f"/api/user/{entity_id(user)}/activationLink")
    match = re.search(r"activateToken=([^&\s\"]+)", str(link))
    if not match:
        raise ApiError(f"Could not read the activation token for {email}: {link}")
    tb.post("/api/noauth/activate",
            {"activateToken": match.group(1), "password": password}, sendActivationMail="false")
    print(f"  + {label} {email} created and activated")
    return user


def cmd_bootstrap(cfg: dict, url: str) -> None:
    print("Bootstrap: tenant, users and customer")
    sysadmin = TB(url)
    sysadmin.login(cfg["thingsboard"]["sysadmin_email"], secret(cfg["thingsboard"]["sysadmin_password_env"]))

    title = cfg["tenant"]["title"]
    tenant = next((t for t in sysadmin.pages("/api/tenants", textSearch=title) if t["title"] == title), None)
    if tenant:
        print(f"  = tenant '{title}' already exists")
    else:
        tenant = sysadmin.post("/api/tenant", {"title": title})
        print(f"  + tenant '{title}' created")

    admin = cfg["tenant"]["admin"]
    ensure_user(
        sysadmin, f"/api/tenant/{entity_id(tenant)}/users", admin["email"],
        {"authority": "TENANT_ADMIN", "tenantId": tenant["id"],
         "firstName": admin.get("first_name", ""), "lastName": admin.get("last_name", "")},
        secret(admin["password_env"]), "tenant admin")

    tenant_tb = TB(url)
    tenant_tb.login(admin["email"], secret(admin["password_env"]))
    customer = get_or_create_customer(tenant_tb, cfg["customer"]["title"])
    for user in cfg["customer"].get("users", []):
        ensure_user(
            tenant_tb, f"/api/customer/{entity_id(customer)}/users", user["email"],
            {"authority": "CUSTOMER_USER", "customerId": customer["id"],
             "firstName": user.get("first_name", ""), "lastName": user.get("last_name", "")},
            secret(user["password_env"]), "customer user")
    print("Done. Next: python scripts/tbconfig.py import")


def get_or_create_customer(tb: TB, title: str) -> dict:
    customer = next((c for c in tb.pages("/api/customers", textSearch=title) if c["title"] == title), None)
    if customer:
        print(f"  = customer '{title}' already exists")
        return customer
    customer = tb.post("/api/customer", {"title": title})
    print(f"  + customer '{title}' created")
    return customer


def tenant_session(cfg: dict, url: str) -> TB:
    admin = cfg["tenant"]["admin"]
    tb = TB(url)
    tb.login(admin["email"], secret(admin["password_env"]))
    return tb


# ----------------------------------------------------------------------------- export
def matches(title: str, only) -> bool:
    return not only or any(o.lower() in title.lower() for o in only)


def cmd_export(cfg: dict, url: str, only) -> None:
    tb = tenant_session(cfg, url)
    print("Export: dashboards")
    count = 0
    for info in tb.pages("/api/tenant/dashboards"):
        if not matches(info["title"], only):
            continue
        dash = tb.get(f"/api/dashboard/{entity_id(info)}")
        for key in DASHBOARD_STRIP:
            dash.pop(key, None)
        path = ROOT / "dashboards" / f"{slug(dash['title'])}.json"
        write_json(path, dash)
        print(f"  -> {path.relative_to(ROOT)}")
        count += 1
    print("Export: device profiles")
    for info in tb.pages("/api/deviceProfiles"):
        if info.get("default") or not matches(info["name"], only):
            continue
        profile = tb.get(f"/api/deviceProfile/{entity_id(info)}")
        for key in PROFILE_STRIP:
            profile.pop(key, None)
        path = ROOT / "device-profiles" / f"{slug(profile['name'])}.json"
        write_json(path, profile)
        print(f"  -> {path.relative_to(ROOT)}")
        count += 1
    print(f"Done: {count} file(s) written. Review with 'git diff', then commit.")
    print("Note: files of things you deleted in ThingsBoard are not removed automatically.")


# ----------------------------------------------------------------------------- import
def cmd_import(cfg: dict, url: str, only) -> None:
    tb = tenant_session(cfg, url)

    print("Import: device profiles")
    existing = {p["name"]: p for p in tb.pages("/api/deviceProfiles")}
    for path in sorted((ROOT / "device-profiles").glob("*.json")):
        body = json.loads(path.read_text(encoding="utf-8"))
        if not matches(body.get("name", ""), only):
            continue
        for key in PROFILE_STRIP:
            body.pop(key, None)
        if body["name"] in existing:
            body["id"] = existing[body["name"]]["id"]
            body["tenantId"] = existing[body["name"]]["tenantId"]
        saved = tb.post("/api/deviceProfile", body)
        print(f"  {'~ updated' if 'id' in body else '+ created'} {body['name']}  ({path.name})")
        existing[body["name"]] = saved

    print("Import: dashboards")
    customer = None
    if cfg.get("dashboards", {}).get("assign_to_customer"):
        customer = get_or_create_customer(tb, cfg["customer"]["title"])
    existing = {d["title"]: d for d in tb.pages("/api/tenant/dashboards")}
    for path in sorted((ROOT / "dashboards").glob("*.json")):
        body = json.loads(path.read_text(encoding="utf-8"))
        if not matches(body.get("title", ""), only):
            continue
        for key in DASHBOARD_STRIP:
            body.pop(key, None)
        updating = body["title"] in existing
        if updating:
            body["id"] = existing[body["title"]]["id"]
            body["tenantId"] = existing[body["title"]]["tenantId"]
        saved = tb.post("/api/dashboard", body)
        print(f"  {'~ updated' if updating else '+ created'} {body['title']}  ({path.name})")
        if customer:
            tb.post(f"/api/customer/{entity_id(customer)}/dashboard/{entity_id(saved)}")
            print(f"    assigned to customer '{customer['title']}'")
    print("Done.")


# ----------------------------------------------------------------------------- main
def main() -> int:
    parser = argparse.ArgumentParser(description="ThingsBoard configuration as code",
                                     formatter_class=argparse.RawDescriptionHelpFormatter,
                                     epilog=__doc__)
    parser.add_argument("command", choices=["bootstrap", "export", "import"])
    parser.add_argument("--config", default=str(ROOT / "config" / "thingsboard.yaml"),
                        help="path to the YAML configuration (default: config/thingsboard.yaml)")
    parser.add_argument("--only", action="append", metavar="TEXT",
                        help="export/import only items whose title contains TEXT (can be repeated)")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    try:
        cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
        url = os.environ.get("TB_URL") or cfg["thingsboard"]["url"]
        if args.command == "bootstrap":
            cmd_bootstrap(cfg, url)
        elif args.command == "export":
            cmd_export(cfg, url, args.only)
        else:
            cmd_import(cfg, url, args.only)
    except ApiError as err:
        print(f"ERROR: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
