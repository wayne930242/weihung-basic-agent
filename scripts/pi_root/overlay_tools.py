"""Pinned Python CLIs declared by the overlay; track ownership separately from version."""

import re
import subprocess

from . import external
from .context import Context
from .jsonfile import read_json
from .paths import overlay_root

NAME = r"[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?"
# PEP 440 exact versions (no wildcards, constraints, URLs, extras or markers).
VERSION = (r"v?(?:[0-9]+!)?[0-9]+(?:\.[0-9]+)*(?:[-_.]?(?:alpha|beta|preview|pre|rc|a|b|c)[-_.]?[0-9]*)?"
           r"(?:-[0-9]+|[-_.]?(?:post|rev|r)[-_.]?[0-9]*)?(?:[-_.]?dev[-_.]?[0-9]*)?(?:\+[a-z0-9]+(?:[-_.][a-z0-9]+)*)?")


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.lower())


def pins() -> dict[str, str]:
    root = overlay_root()
    specs = read_json(root / 'overlay.json').get('uvTools', []) if root else []
    if not isinstance(specs, list):
        raise ValueError('overlay.json uvTools must be a list of name==version pins')
    result = {}
    for spec in specs:
        if not isinstance(spec, str) or not re.fullmatch(f'{NAME}=={VERSION}', spec, re.I | re.ASCII):
            raise ValueError(f'overlay.json uvTools: expected an exact name==version pin, got {spec!r}')
        name = normalize(spec.split('==')[0])
        if name in result:
            raise ValueError(f'overlay.json uvTools: duplicate tool {name}')
        result[name] = spec
    return result


def reconcile(ctx: Context, desired: dict[str, str]) -> None:
    records = ctx.state.get('overlay_uv_tools', {})
    if ctx.skip_external or not (desired or records):
        return
    external.require('uv', 'install uv to manage overlay.json uvTools')
    listing = subprocess.run(['uv', 'tool', 'list'], env=external.environment(ctx.home), check=True,
                             capture_output=True, text=True).stdout
    installed = {normalize(name): version for name, version in
                 re.findall(rf'^({NAME}) v(\S+)', listing, re.M | re.I | re.ASCII)}
    ctx.state['overlay_uv_tools'] = records
    for name, spec in desired.items():
        if name not in records:
            records[name] = {'preinstalled': name in installed}
            ctx.save()
        if installed.get(name) != spec.split('==')[1]:
            force = ['--force'] if name in installed else []
            external.run(['uv', 'tool', 'install', *force, spec], ctx.home)
    for name in records.keys() - desired.keys():
        if not records[name]['preinstalled'] and name in installed:
            external.run(['uv', 'tool', 'uninstall', name], ctx.home)
        del records[name]
        ctx.save()


def apply(ctx: Context) -> None:
    reconcile(ctx, pins())


def restore(ctx: Context) -> None:
    reconcile(ctx, {})
