"""Tests for digest-pinned rootless Podman ops-container pins and bundle factory (Wave 5)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import yaml

from ops.ops_containers import podman_ops_factory as factory


def _resign(bundle: dict) -> dict:
    """Recompute files_sha256 and manifest.json so structural checks are tested past hash mismatch."""
    b = copy.deepcopy(bundle)
    hashes = {
        k: factory._sha256_text(v)
        for k, v in sorted(b["files"].items())
        if k != "manifest.json"
    }
    b["manifest"]["files_sha256"] = hashes
    b["files"]["manifest.json"] = json.dumps(b["manifest"], indent=2, sort_keys=True) + "\n"
    return b


def test_ops_pins_valid_and_dispositions_honest():
    pins = factory.load_ops_pins()
    assert pins["runtime"] == "rootless_podman_wsl_hexgenie"
    assert pins["wsl_distro"] == "hexgenie"
    assert pins["containers_pulled"] is False
    assert pins["containers_tested_live"] is False
    assert pins["d13_counsel_cleared"] is False
    assert pins["root_pins_yaml_untouched"] is True
    assert set(pins["images"]) == {"actual_server", "postgres", "wger_server", "valkey", "nginx"}
    assert pins["images"]["actual_server"]["loopback_port"] == 18610
    assert pins["images"]["nginx"]["loopback_port"] == 18650
    assert pins["images"]["postgres"]["loopback_port"] is None
    assert "PYSEC-2023-143" in pins["images"]["wger_server"]["osv"]["ids"]
    assert "PYSEC-2023-144" in pins["images"]["wger_server"]["osv"]["ids"]
    assert pins["dispositions"]["firefly_iii"] == "REJECTED_DUPLICATE"
    assert pins["dispositions"]["dolibarr"] == "HOLD_UNTIL_NEEDED"
    assert pins["dispositions"]["twenty_crm"] == "HOLD_UNTIL_NEEDED"
    assert pins["dispositions"]["mariadb"] == "DEFERRED_UNLESS_POSTGRES_FAILS_DOLIBARR"


def test_release_age_gate_rejects_young_and_future_images(tmp_path: Path):
    base = json.loads(factory.DEFAULT_PINS_PATH.read_text(encoding="utf-8"))
    # 2 days old fails 7-day release age gate.
    young = copy.deepcopy(base)
    young["images"]["actual_server"]["published_at"] = "2026-12-23T21:00:00Z"
    p_young = tmp_path / "young.json"
    p_young.write_text(json.dumps(young), encoding="utf-8")
    with pytest.raises(ValueError, match="7-day release age"):
        factory.load_ops_pins(p_young)

    # Future timestamp fails.
    future = copy.deepcopy(base)
    future["images"]["actual_server"]["published_at"] = "2027-01-01T00:00:00Z"
    p_future = tmp_path / "future.json"
    p_future.write_text(json.dumps(future), encoding="utf-8")
    with pytest.raises(ValueError, match="future"):
        factory.load_ops_pins(p_future)

    # M1: forging checked_at into the future cannot bypass the 7-day release age gate.
    forged = copy.deepcopy(base)
    forged["checked_at"] = "2030-01-01T00:00:00Z"
    forged["images"]["actual_server"]["published_at"] = "2030-01-01T00:00:00Z"
    p_forged = tmp_path / "forged_checked_at.json"
    p_forged.write_text(json.dumps(forged), encoding="utf-8")
    with pytest.raises(ValueError, match="checked_at is in the future"):
        factory.load_ops_pins(p_forged)


def test_pin_validation_ports_and_osv_disclosure(tmp_path: Path):
    base = json.loads(factory.DEFAULT_PINS_PATH.read_text(encoding="utf-8"))

    def _bad(label: str, mut):
        d = copy.deepcopy(base)
        mut(d)
        p = tmp_path / f"{label}.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        with pytest.raises(ValueError):
            factory.load_ops_pins(p)

    _bad("missing_cport", lambda d: d["images"]["actual_server"].pop("container_port"))
    _bad("null_actual_port", lambda d: d["images"]["actual_server"].__setitem__("loopback_port", None))
    _bad("null_nginx_port", lambda d: d["images"]["nginx"].__setitem__("loopback_port", None))
    _bad("pg_port_set", lambda d: d["images"]["postgres"].__setitem__("loopback_port", 18690))
    _bad("valkey_port_set", lambda d: d["images"]["valkey"].__setitem__("loopback_port", 18691))
    _bad("wger_port_set", lambda d: d["images"]["wger_server"].__setitem__("loopback_port", 18692))
    _bad("missing_osv", lambda d: d["images"]["wger_server"].pop("osv"))
    _bad("missing_pysec", lambda d: d["images"]["wger_server"]["osv"].__setitem__("ids", ["PYSEC-2023-144"]))


def test_runtime_readiness_uids_env_secrets_and_sql():
    bundle = factory.generate_ops_bundle(profile="actual_and_wger")
    doc = yaml.safe_load(bundle["files"]["podman-compose.ops.yml"])
    svcs = doc["services"]

    # B1 & uid invariants.
    assert svcs["actual"]["user"] == "1001:1001"
    assert svcs["postgres"]["user"] == "70:70"
    assert svcs["wger-nginx"]["user"] == "101:101"

    # I3: TCP pg_isready waits until init completes.
    pg_hc = svcs["postgres"]["healthcheck"]["test"]
    assert "-h" in pg_hc and "127.0.0.1" in pg_hc

    # B3, B4, I1, M3: wger environment names match upstream v2.7.
    for svc_name in ("wger-web", "wger-celery-worker", "wger-celery-beat"):
        env = svcs[svc_name]["environment"]
        assert env["DJANGO_CACHE_CLIENT_CLASS"] == "django_redis.client.DefaultClient"
        assert env["USE_CELERY"] == "True"
        assert env["CELERY_BROKER"] == "redis://valkey:6379/2"
        assert env["CELERY_BACKEND"] == "redis://valkey:6379/2"
        assert env["WGER_USE_GUNICORN"] == "True"
        assert env["DJANGO_PERFORM_MIGRATIONS"] == "True"
        assert env["ALLOW_REGISTRATION"] == "False"
        assert env["ALLOW_GUEST_USERS"] == "False"
        assert "CELERY_BROKER_URL" not in env
        assert "CELERY_RESULT_BACKEND" not in env

    # B2 & I2: secret permissions work for uid 70 and uid 1000; default admin warning present.
    readme = bundle["files"]["secrets.README.txt"]
    assert "chmod 700" in readme and "chmod 644" in readme and "chmod 600" not in readme
    assert "admin / adminadmin" in readme

    # M4: postgres init script reads password server-side without passing it on psql argv.
    init_sh = bundle["files"]["postgres/init/01-init-apps.sh"]
    assert "pg_read_file('/run/secrets/wger_db_password', 0, 4096)" in init_sh
    assert "format(" in init_sh and "%L" in init_sh and "NOSUPERUSER" in init_sh
    assert "-v wger_pass" not in init_sh


@pytest.mark.parametrize("profile", ["actual", "actual_and_wger"])
def test_generate_audit_and_cli_round_trip(tmp_path: Path, capsys: pytest.CaptureFixture[str], profile: str):
    bundle = factory.generate_ops_bundle(profile=profile)
    assert factory.audit_ops_bundle(bundle) == {"ok": True, "errors": []}

    # Deterministic regeneration.
    again = factory.generate_ops_bundle(profile=profile)
    assert bundle == again

    out = tmp_path / f"bundle-{profile}"
    rc = factory.main(["generate", "--profile", profile, "--out", str(out)])
    assert rc == 0
    gen_out = json.loads(capsys.readouterr().out)
    assert gen_out["ok"] is True and gen_out["containers_pulled"] is False

    rc_aud = factory.main(["audit", "--dir", str(out)])
    assert rc_aud == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "errors": []}

    # Extra directory fails audit.
    (out / "extra").mkdir()
    assert factory.main(["audit", "--dir", str(out)]) == 1
    assert "unexpected directory" in capsys.readouterr().out


def test_tamper_mutations_all_rejected():
    base = factory.generate_ops_bundle(profile="actual_and_wger")
    doc_base = yaml.safe_load(base["files"]["podman-compose.ops.yml"])

    def _mutate_compose(fn):
        b = copy.deepcopy(base)
        d = copy.deepcopy(doc_base)
        fn(d)
        b["files"]["podman-compose.ops.yml"] = yaml.safe_dump(d, sort_keys=False)
        return _resign(b)

    cases = [
        ("floating_latest", lambda d: d["services"]["actual"].__setitem__("image", "ghcr.io/actualbudget/actual-server:latest")),
        ("floating_16_alpine", lambda d: d["services"]["postgres"].__setitem__("image", "docker.io/library/postgres:16-alpine")),
        ("tag_and_digest", lambda d: d["services"]["actual"].__setitem__(
            "image", "ghcr.io/actualbudget/actual-server:26.12.0@sha256:" + ("a" * 64)
        )),
        ("unpinned_digest", lambda d: d["services"]["actual"].__setitem__(
            "image", "ghcr.io/actualbudget/actual-server@sha256:" + ("b" * 64)
        )),
        ("port_8080_collision", lambda d: d["services"]["actual"].__setitem__("ports", ["127.0.0.1:8080:5006"])),
        ("port_8081_collision", lambda d: d["services"]["actual"].__setitem__("ports", ["127.0.0.1:8081:5006"])),
        ("port_3000_collision", lambda d: d["services"]["actual"].__setitem__("ports", ["127.0.0.1:3000:5006"])),
        ("port_8000_collision", lambda d: d["services"]["wger-nginx"].__setitem__("ports", ["127.0.0.1:8000:8080"])),
        ("port_8085_collision", lambda d: d["services"]["actual"].__setitem__("ports", ["127.0.0.1:8085:5006"])),
        ("wildcard_bind", lambda d: d["services"]["actual"].__setitem__("ports", ["0.0.0.0:18610:5006"])),
        ("bare_port_bind", lambda d: d["services"]["actual"].__setitem__("ports", ["18610:5006"])),
        ("postgres_published", lambda d: d["services"]["postgres"].__setitem__("ports", ["127.0.0.1:18699:5432"])),
        ("valkey_published", lambda d: d["services"]["valkey"].__setitem__("ports", ["127.0.0.1:18698:6379"])),
        ("wger_web_published", lambda d: d["services"]["wger-web"].__setitem__("ports", ["127.0.0.1:18697:8000"])),
        ("second_postgres", lambda d: d["services"].__setitem__("postgres2", copy.deepcopy(d["services"]["postgres"]))),
        ("mariadb_image", lambda d: d["services"]["postgres"].__setitem__(
            "image", "docker.io/library/mariadb@sha256:" + ("c" * 64)
        )),
        ("restart_unless_stopped", lambda d: d["services"]["actual"].__setitem__("restart", "unless-stopped")),
        ("privileged_true", lambda d: d["services"]["actual"].__setitem__("privileged", True)),
        ("cap_add", lambda d: d["services"]["actual"].__setitem__("cap_add", ["NET_ADMIN"])),
        ("missing_cap_drop", lambda d: d["services"]["actual"].pop("cap_drop")),
        ("missing_nnp", lambda d: d["services"]["actual"].__setitem__("security_opt", [])),
        ("allow_registration", lambda d: d["services"]["wger-web"]["environment"].__setitem__("ALLOW_REGISTRATION", "True")),
        ("env_file_dot_env", lambda d: d["services"]["wger-web"].__setitem__("env_file", [".env.ops"])),
        ("inline_db_password", lambda d: d["services"]["wger-web"]["environment"].__setitem__("DJANGO_DB_PASSWORD", "plaintext")),
        ("inline_pg_password", lambda d: d["services"]["postgres"]["environment"].__setitem__("POSTGRES_PASSWORD", "plaintext")),
        ("internal_net_exposed", lambda d: d["networks"]["ops_db_net"].__setitem__("internal", False)),
        ("repo_secret_path", lambda d: d["secrets"]["wger_db_password"].__setitem__("file", "./secrets/wger_db_password")),
        ("missing_actual_user", lambda d: d["services"]["actual"].pop("user")),
        ("pg_health_no_tcp", lambda d: d["services"]["postgres"]["healthcheck"].__setitem__(
            "test", ["CMD", "pg_isready", "-U", "hexgenie_pgadmin", "-d", "postgres"]
        )),
        ("missing_cache_client_class", lambda d: d["services"]["wger-web"]["environment"].pop("DJANGO_CACHE_CLIENT_CLASS")),
        ("ignored_celery_broker_url", lambda d: d["services"]["wger-web"]["environment"].__setitem__(
            "CELERY_BROKER_URL", "redis://valkey:6379/2"
        )),
        ("celery_disabled", lambda d: d["services"]["wger-web"]["environment"].__setitem__("USE_CELERY", "False")),
        ("gunicorn_disabled", lambda d: d["services"]["wger-web"]["environment"].__setitem__("WGER_USE_GUNICORN", "False")),
    ]
    for name, mut in cases:
        res = factory.audit_ops_bundle(_mutate_compose(mut))
        assert res["ok"] is False, f"expected failure for {name}"
        assert res["errors"], f"expected error details for {name}"

    # Forged manifest flags must fail.
    for flag in ("containers_pulled", "containers_tested_live", "d13_counsel_cleared"):
        b = copy.deepcopy(base)
        b["manifest"][flag] = True
        b["files"]["manifest.json"] = json.dumps(b["manifest"], indent=2, sort_keys=True) + "\n"
        assert factory.audit_ops_bundle(b)["ok"] is False, f"expected failure for forged {flag}"

    # Duplicate YAML key rejected by _UniqueKeyLoader.
    dup_b = copy.deepcopy(base)
    dup_b["files"]["podman-compose.ops.yml"] += "\n# dup test\nservices:\n  extra: {}\n"
    dup_b = _resign(dup_b)
    dup_res = factory.audit_ops_bundle(dup_b)
    assert dup_res["ok"] is False and any("duplicate key" in e for e in dup_res["errors"])

    # Tampered init SQL, entrypoint script, and nginx.conf must fail.
    for rel in ("postgres/init/01-init-apps.sh", "wger/entrypoint-secrets.sh", "wger/nginx.conf"):
        b = copy.deepcopy(base)
        b["files"][rel] += "\n# tampered\n"
        b = _resign(b)
        assert factory.audit_ops_bundle(b)["ok"] is False, f"expected failure for tampered {rel}"
