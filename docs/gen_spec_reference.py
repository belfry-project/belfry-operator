#!/usr/bin/env python3
"""Generate docs/user-guide/spec-reference.md from the CRDs and the role defaults.

Run it from the root of the repository after you change a CRD or a role default:

    python3 docs/gen_spec_reference.py

It needs PyYAML. The defaults come from the CRD when the CRD has one, and from
the defaults file of the role otherwise.
"""

import os
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = DOCS / "user-guide" / "spec-reference.md"

KINDS = [
    ("AWX", "awxs", "v1beta1", ["installer"]),
    ("AWXBackup", "awxbackups", "v1beta1", ["backup"]),
    ("AWXRestore", "awxrestores", "v1beta1", ["restore"]),
    ("AWXMeshIngress", "awxmeshingresses", "v1alpha1", ["mesh_ingress"]),
]

# Descriptions for fields that have none in the CRD, or where the CRD text is not
# enough. Each note was checked against the roles.
NOTES = {
    "AWX": {
        "deployment_type": "Prefix of the names and labels of the objects. Keep the default.",
        "kind": "Kind of the resource. Keep the default.",
        "api_version": "API version of the resource. Keep the default.",
        "task_args": "Arguments of the command of the task container.",
        "task_command": "Command of the task container. Empty: the command of the image.",
        "web_args": "Arguments of the command of the web container.",
        "web_command": "Command of the web container. Empty: the command of the image.",
        "rsyslog_args": "Arguments of the command of the rsyslog container.",
        "rsyslog_command": "Command of the rsyslog container. Empty: the command of the image.",
        "task_extra_env": "Extra environment variables of the task container, as a literal block.",
        "web_extra_env": "Extra environment variables of the web container, as a literal block.",
        "rsyslog_extra_env": "Extra environment variables of the rsyslog container, as a literal block.",
        "ee_extra_env": "Extra environment variables of the ee container, as a literal block.",
        "projects_use_existing_claim": "Not used by the operator. Set `projects_existing_claim` instead.",
        "postgres_keep_pvc_after_upgrade": "Deprecated and not used. The operator always keeps the old volume after a PostgreSQL upgrade.",
        "development_mode": "For development only. Mounts the host path `/awx_devel` into the pods.",
        "public_base_url": "When set, the operator creates and mounts a page that redirects to this URL.",
        "create_preload_data": "Whether to run `awx-manage create_preload_data` when the instance is initialized, which creates the demo data.",
        "idle_deployment": "Scale the web and task deployments (and the database) down to 0.",
        "postgres_security_context_settings": "Key/values that will be set under the container-level securityContext field of the postgres container.",
        "extra_settings": "Extra settings for Belfry, a list of `setting` and `value`. See [Extra Settings](advanced-configuration/extra-settings.md).",
        "extra_settings_files": "ConfigMaps or Secrets with extra settings files. See [Extra Settings](advanced-configuration/extra-settings.md).",
    },
}

# Pages of the user guide that explain a group of fields. A field links to the first
# page that mentions it in backticks or in the first column of a table.
SKIP_PAGES = {"spec-reference.md"}


def load_defaults(roles):
    result = {}
    for role in roles:
        path = ROOT / "roles" / role / "defaults" / "main.yml"
        if path.exists():
            result.update(yaml.safe_load(path.read_text()) or {})
    return result


def fmt_default(name, prop, defaults):
    if "default" in prop:
        value = prop["default"]
    elif name in defaults:
        value = defaults[name]
    else:
        return "not set"
    if value in ("", None):
        return "not set"
    if isinstance(value, bool):
        return f"`{str(value).lower()}`"
    if isinstance(value, str):
        if "{{" in value:
            return "set by the operator"
        return "`" + "; ".join(line.strip() for line in value.strip().splitlines()) + "`"
    text = yaml.safe_dump(value, default_flow_style=True, width=1000).strip()
    if text.endswith("..."):
        text = text[:-3].strip()
    if "{{" in text:
        return "set by the operator"
    return f"`{text}`"


def page_index(kind):
    pages = {}
    for md in sorted((DOCS / "user-guide").rglob("*.md")):
        if md.name in SKIP_PAGES or md.name == "external-login.md":
            continue
        # The mesh ingress page documents the fields of AWXMeshIngress, not those of AWX
        if (md.name == "mesh-ingress.md") != (kind == "AWXMeshIngress"):
            continue
        text = md.read_text()
        for name in re.findall(r"`([a-z][a-z0-9_]+)`", text):
            pages.setdefault(name, md)
        for name in re.findall(r"^\|\s*\**`?([a-z][a-z0-9_]+)`?\**\s*\|", text, flags=re.M):
            pages.setdefault(name, md)
    return pages


def clean(text):
    return " ".join((text or "").split()).replace("|", "\\|")


def main():
    out = [
        "# Custom resource reference",
        "",
        "<!-- This page is generated by docs/gen_spec_reference.py. Do not edit it by hand. -->",
        "",
        "This page lists every field of the custom resources of the operator, from the CRDs in `config/crd/bases/`. "
        "The pages of the user guide explain the most used fields in more detail; a link in the last column points to them.",
        "",
        "Most values of type `string` that hold Kubernetes objects (for example `tolerations`, `node_selector` and `extra_volumes`) are "
        "given as a literal block (`|`), not as nested YAML.",
        "",
        "The defaults are those of the CRD, or else those of the role in `roles/`. "
        "\"not set\" means that the operator does not set the field and the cluster default applies.",
        "",
        "To see the text from the CRD on your cluster, run for example `kubectl explain awx.spec`.",
        "",
    ]
    for kind, plural, version, roles in KINDS:
        crd = yaml.safe_load((ROOT / "config" / "crd" / "bases" / f"awx.ansible.com_{plural}.yaml").read_text())
        ver = next(v for v in crd["spec"]["versions"] if v["name"] == version)
        spec = ver["schema"]["openAPIV3Schema"]["properties"]["spec"]
        required = set(spec.get("required", []))
        defaults = load_defaults(roles)
        notes = NOTES.get(kind, {})
        pages = page_index(kind)
        out += [
            f"## {kind}",
            "",
            f"`apiVersion: awx.ansible.com/{version}`, `kind: {kind}`. Fields of `spec`:",
            "",
            "| Field | Type | Default | Description | More |",
            "| ----- | ---- | ------- | ----------- | ---- |",
        ]
        for name in sorted(spec["properties"]):
            prop = spec["properties"][name]
            desc = clean(notes.get(name) or prop.get("description"))
            enum = prop.get("enum")
            if enum and "Allowed:" not in desc:
                desc = (desc + " " if desc else "") + "Allowed: " + ", ".join(f"`{e}`" for e in enum) + "."
            label = f"`{name}`" + (" (required)" if name in required else "")
            page = pages.get(name)
            more = ""
            if page:
                rel = os.path.relpath(page, OUT.parent).replace(os.sep, "/")
                more = f"[{page.stem.replace('-', ' ')}]({rel})"
            out.append(f"| {label} | {prop.get('type', '')} | {fmt_default(name, prop, defaults)} | {desc} | {more} |")
        out.append("")
    OUT.write_text("\n".join(out))


if __name__ == "__main__":
    sys.exit(main())
