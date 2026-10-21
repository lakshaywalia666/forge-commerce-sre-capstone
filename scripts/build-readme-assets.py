#!/usr/bin/env python3
"""Generate the README's original vector diagrams and illustrated GIF locally.

Requires Pillow for the GIF. No application dependencies, network services,
private keys or live telemetry are used. Screenshots are maintained separately.
"""
from html import escape
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / 'docs/assets/readme'
FONT = 'Segoe UI,Inter,Arial,sans-serif'
ICONS = {
    'terminal': '<path d="m5 7 5 5-5 5m8 0h6"/>',
    'git': '<circle cx="7" cy="5" r="2"/><circle cx="7" cy="19" r="2"/><circle cx="18" cy="7" r="2"/><path d="M7 7v10m0-3c0-5 11-1 11-5"/>',
    'check': '<path d="m5 12 4 4L19 6"/>',
    'shield': '<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6z"/><path d="m8 12 3 3 5-6"/>',
    'server': '<rect x="3" y="3" width="18" height="7" rx="2"/><rect x="3" y="14" width="18" height="7" rx="2"/><path d="M7 6.5h.1M7 17.5h.1M13 6.5h4M13 17.5h4"/>',
    'db': '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/>',
    'box': '<path d="m12 2 10 6-10 6L2 8zm0 12v9M2 8v10l10 5 10-5V8M7 5l10 6"/>',
    'pulse': '<path d="M2 13h5l3-8 4 15 3-7h5"/>',
    'key': '<circle cx="8" cy="8" r="5"/><path d="m12 12 9 9m-4-4 3-3m-6 0 3-3"/>',
    'repeat': '<path d="m18 3 3 3-3 3M3 11V8a2 2 0 0 1 2-2h16M6 21l-3-3 3-3m15-2v3a2 2 0 0 1-2 2H3"/>',
    'store': '<path d="M4 9h16v12H4zm-2 0 3-6h14l3 6M9 21v-7h6v7"/>',
    'network': '<circle cx="12" cy="5" r="3"/><circle cx="5" cy="19" r="3"/><circle cx="19" cy="19" r="3"/><path d="M12 8v4m-7 4v-4h14v4"/>',
    'atom': '<circle cx="12" cy="12" r="1"/><ellipse cx="12" cy="12" rx="11" ry="4"/><ellipse cx="12" cy="12" rx="11" ry="4" transform="rotate(60 12 12)"/><ellipse cx="12" cy="12" rx="11" ry="4" transform="rotate(120 12 12)"/>',
    'file': '<path d="M5 2h9l5 5v15H5zm9 0v6h5M8 12h8M8 16h8"/>',
    'flame': '<path d="M14 2c2 7-4 6-1 11 2-1 3-2 3-4 7 7 4 13-4 13S1 15 6 10c-1 6 4 7 4 3 0-3 0-6 4-11z"/>',
}
THEMES = {
    'dark': dict(bg='#0b1220', panel='#111d30', line='#2a3c56', text='#edf4fc', muted='#a2b5cd', accent='#ffae73', teal='#57d7bd', purple='#b5a0ff', grid='#152238'),
    'light': dict(bg='#f7f9fd', panel='#ffffff', line='#d5dfeb', text='#14253d', muted='#536982', accent='#a64a16', teal='#0f7665', purple='#7455b7', grid='#e9eef5'),
}


def text(x, y, content, size=20, color='#edf4fc', weight=400, extra=''):
    return f'<text x="{x}" y="{y}" fill="{color}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" {extra}>{escape(content)}</text>'


def icon(name, x, y, color, size=28):
    return f'<g transform="translate({x} {y}) scale({size / 24})" fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</g>'


def rect(x, y, w, h, fill, stroke='none', radius=14):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" stroke="{stroke}"/>'


def svg(width, height, title, body, theme):
    c = THEMES[theme]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
<title id="title">{escape(title)}</title><desc id="desc">Original Forge Lab documentation illustration. Static diagram, not live system telemetry.</desc>
<defs><pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse"><path d="M32 0H0V32" fill="none" stroke="{c['grid']}" stroke-width="1"/></pattern><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="m1 1 8 4-8 4" fill="none" stroke="{c['muted']}" stroke-width="1.6"/></marker></defs>
{rect(0, 0, width, height, c['bg'], c['line'], 22)}<rect width="{width}" height="{height}" fill="url(#grid)" rx="22"/>{body}</svg>\n'''


def hero(theme):
    c = THEMES[theme]
    body = text(48, 49, 'ENGINEERING LAB   /   001', 14, c['muted'], 600, 'letter-spacing="3"')
    body += icon('flame', 48, 83, c['accent'], 67)
    body += text(133, 151, 'FORGE', 86, c['text'], 750, 'letter-spacing="-3"')
    body += text(420, 151, '.', 86, c['accent'], 750)
    body += text(49, 211, 'Local infrastructure. Real failure modes.', 28, c['text'], 500)
    body += text(49, 250, 'DEVOPS  /  DEVSECOPS  /  PLATFORM ENGINEERING  /  SRE', 14, c['muted'], 600, 'letter-spacing="1"')
    for y, name, sub, glyph, color in ((65, 'BUILD & VERIFY', 'Gateway / Ubuntu WSL / AMD64', 'terminal', c['purple']), (163, 'DEPLOY & OPERATE', 'Mac / Ubuntu VM / ARM64', 'server', c['teal'])):
        body += rect(774, y, 376, 80, c['panel'], c['line'])
        body += icon(glyph, 796, y + 22, color, 34)
        body += text(849, y + 31, name, 18, c['text'], 650)
        body += text(849, y + 57, sub, 15, c['muted'])
    body += f'<path d="M962 145v18" stroke="{c["accent"]}" stroke-width="2"/>'
    body += text(802, 280, 'CONNECTED THROUGH TAILSCALE', 14, c['muted'], 600, 'letter-spacing="1.2"')
    body += f'<path d="M48 310h1104" stroke="{c["line"]}"/>'
    body += text(49, 349, 'PINNED MULTI-ARCH BUILDS', 13, c['teal'], 650, 'letter-spacing="1.4"')
    body += text(375, 349, 'DURABLE WORKFLOWS', 13, c['purple'], 650, 'letter-spacing="1.4"')
    body += text(744, 349, 'EVIDENCE BEFORE PROMOTION', 13, c['accent'], 650, 'letter-spacing="1.4"')
    (OUT / f'hero-{theme}.svg').write_text(svg(1200, 384, 'Forge Lab: build, operate and recover real local infrastructure', body, theme), encoding='utf-8', newline='\n')


def architecture(theme):
    c = THEMES[theme]
    body = text(44, 52, 'THE SYSTEM, END TO END', 28, c['text'], 700)
    body += text(44, 85, 'Implemented architecture · Acceptance snapshot: 21 October 2026', 18, c['muted'])
    xs = [58, 394, 730, 1066]
    width = 276

    def band(y, h, number, title, subtitle, color):
        return rect(28, y, 1324, h, c['panel'], c['line'], 18) + text(50, y + 34, number, 17, color, 750) + text(99, y + 34, title, 20, c['text'], 650) + text(99, y + 61, subtitle, 16, c['muted'])

    def node(x, y, title, lines, glyph, color):
        result = rect(x, y, width, 116, c['bg'], c['line'], 12)
        result += icon(glyph, x + 17, y + 17, color, 26)
        result += text(x + 56, y + 38, title, 21, c['text'], 650)
        for i, line in enumerate(lines):
            result += text(x + 18, y + 72 + i * 23, line, 16, c['muted'])
        return result

    def arrow(points, color=None, dashed=False):
        dash = 'stroke-dasharray="5 6"' if dashed else ''
        return f'<path d="{points}" fill="none" stroke="{color or c["muted"]}" stroke-width="2" {dash} marker-end="url(#arrow)"/>'

    body += band(118, 240, '01', 'SOURCE + BUILD', 'Private GitHub coordinates · Gateway WSL executes', c['purple'])
    for x, title, lines, glyph in zip(xs, ['Git → Actions', 'Native AMD64 CI', 'Scan + attest', 'OCI archives'], [('Trusted main-branch push', 'Repository-scoped runner'), ('Go race / vet + React tests', 'Real PostgreSQL + RabbitMQ'), ('Trivy · Gitleaks · Syft', 'SBOM · provenance · OPA'), ('AMD64 + ARM64 artifacts', 'Unsigned until all gates pass')], ['git', 'terminal', 'shield', 'box']):
        body += node(x, 213, title, lines, glyph, c['purple'])
    for x in xs[:-1]: body += arrow(f'M{x + width} 271h60', c['purple'])

    body += band(405, 240, '02', 'NATIVE ACCEPTANCE + RELEASE', 'Mac tests archives → Gateway signs → Independent Mac verifier plans promotion', c['accent'])
    for x, title, lines, glyph in zip(xs, ['SSH + Tailscale', 'Native ARM64 CI', 'Sign → verify', 'Patch promotion'], [('Transfer exact OCI archives', 'Verify transferred SHA256'), ('Disposable database tests', 'Crash / retry acceptance'), ('Gateway signer / Mac verifier', 'Signature / commit / policy'), ('Dump + separate DB restore', 'Replace API / relay / worker')], ['network', 'server', 'key', 'check']):
        body += node(x, 500, title, lines, glyph, c['accent'])
    for x in xs[:-1]: body += arrow(f'M{x + width} 558h60', c['accent'])
    body += arrow('M1204 329v40H14v189H58', c['purple'])
    body += text(426, 393, 'Native ARM64 acceptance completes before Gateway signs the final release.', 17, c['muted'])

    body += band(692, 378, '03', 'COMMERCE RUNTIME', 'Five containers + browser UI · Transactions, durable events and idempotent processing', c['teal'])
    runtime_xs = [58, 562, 1066]
    for x, title, lines, glyph in zip(runtime_xs, ['Forge Supply', 'Commerce API', 'PostgreSQL'], [('React storefront + themes', 'Cart / retry recovery / status'), ('Go HTTP + OpenAPI', 'Atomic inventory reservation'), ('Orders / payments / outbox', 'Inbox + fake-charge ledger')], ['store', 'terminal', 'db']):
        body += node(x, 783, title, lines, glyph, c['teal'])
    body += arrow('M334 841h228', c['teal']) + arrow('M838 841h228', c['teal'])
    for x, title, lines, glyph in zip(runtime_xs, ['Payment worker', 'RabbitMQ', 'Outbox relay'], [('Fake provider + settlement', 'Inbox dedupe · ACK after commit'), ('Persistent messages + DLQ', 'At-least-once delivery'), ('Reads durable pending events', 'Publisher confirms + recovery')], ['repeat', 'network', 'file']):
        body += node(x, 931, title, lines, glyph, c['teal'])
    body += arrow('M1204 899v32', c['teal']) + arrow('M1066 989H838', c['teal']) + arrow('M562 989H334', c['teal'])
    body += arrow('M196 1047v40H1364V841h-22', c['teal'], True)
    body += text(485, 1109, 'Worker commits settlement in PostgreSQL; the storefront polls current state.', 16, c['muted'])
    body += arrow('M1204 616v76', c['accent'])
    body += text(235, 681, 'The database, broker and monitoring containers are retained during patch promotion.', 16, c['muted'])

    body += band(1142, 240, '04', 'OBSERVABILITY + RECOVERY', 'Four monitoring services · Bounded telemetry · Verified backup evidence', c['teal'])
    for x, title, lines, glyph in zip(runtime_xs, ['OTel Collector', 'Prometheus + Tempo', 'Grafana'], [('API / relay / worker signals', 'Bounded metrics + trace export'), ('Metrics, alert rules + traces', 'Missing data stays unknown'), ('Provisioned runtime dashboard', 'Trace / latency / backlog views')], ['pulse', 'db', 'pulse']):
        body += node(x, 1237, title, lines, glyph, c['teal'])
    body += arrow('M334 1295h228', c['teal']) + arrow('M838 1295h228', c['teal'])
    body += arrow('M28 841H14v454H58', c['teal'], True)
    body += text(44, 1426, 'Durability ≠ high availability. Native tests, verified restores and rollout evidence define the demonstrated guarantees.', 17, c['muted'])
    body += text(44, 1460, 'Kubernetes, Argo CD, identity, secrets rotation and PITR are separate roadmap profiles.', 17, c['muted'])
    (OUT / f'architecture-{theme}.svg').write_text(svg(1380, 1490, 'Forge implemented architecture: GitHub, Gateway CI, verified Mac promotion, commerce and observability', body, theme), encoding='utf-8', newline='\n')


def stack(theme):
    c = THEMES[theme]
    tools = [('Go', 'terminal'), ('React + TS', 'atom'), ('PostgreSQL', 'db'), ('RabbitMQ', 'network'), ('Docker', 'box'), ('GitHub Actions', 'git'), ('Tailscale', 'network'), ('OpenTelemetry', 'pulse'), ('Prometheus', 'pulse'), ('Grafana + Tempo', 'pulse'), ('Trivy + Gitleaks', 'shield'), ('Syft', 'file'), ('Cosign', 'key'), ('OPA', 'shield')]
    body = ''
    for i, (name, glyph) in enumerate(tools):
        x, y = 14 + (i % 7) * 168, 14 + (i // 7) * 65
        color = [c['teal'], c['purple'], c['accent']][i % 3]
        body += rect(x, y, 158, 54, c['panel'], c['line'], 10)
        body += icon(glyph, x + 10, y + 14, color, 23)
        body += text(x + 43, y + 33, name, 13, c['text'], 600)
    (OUT / f'stack-{theme}.svg').write_text(svg(1200, 144, 'Implemented Forge tools: application, runtime, telemetry and release security', body, theme), encoding='utf-8', newline='\n')


def font(size, bold=False):
    options = [Path('C:/Windows/Fonts') / ('segoeuib.ttf' if bold else 'segoeui.ttf'), Path('/usr/share/fonts/truetype/dejavu') / ('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf')]
    for path in options:
        if path.exists(): return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size=size)


def flow():
    c = THEMES['dark']
    names = [('COMMIT', 'Git'), ('TEST', 'AMD64 + ARM64'), ('SCAN', 'Source + images'), ('SIGN', 'Release evidence'), ('VERIFY', 'Mac trust gate'), ('PROMOTE', 'Preserve data')]
    body = text(30, 33, 'THE RELEASE PATH', 14, c['muted'], 650, 'letter-spacing="2"')
    for i, (name, label) in enumerate(names):
        x = 28 + i * 194
        body += rect(x, 63, 174, 83, c['panel'], c['line'], 12) + text(x + 15, 94, name, 18, c['text'], 650) + text(x + 15, 122, label, 13, c['muted'])
        if i < 5: body += f'<path d="M{x + 174} 105h20" stroke="{c["teal"]}" stroke-width="2"/>'
    body += text(30, 184, 'Illustrated workflow · This animation is not a live CI or health indicator.', 14, c['muted'])
    (OUT / 'delivery-flow-static.svg').write_text(svg(1200, 210, 'Static alternative: commit, test, scan, sign, verify and promote', body, 'dark'), encoding='utf-8', newline='\n')
    frames = []
    palette = None
    for n in range(72):
        im = Image.new('RGB', (1200, 210), c['bg'])
        draw = ImageDraw.Draw(im)
        draw.rounded_rectangle((0, 0, 1199, 209), radius=18, outline=c['line'])
        draw.text((29, 17), 'THE RELEASE PATH', fill=c['muted'], font=font(14, True))
        phase = n / 12
        active = min(int(phase), 5)
        for i, (name, label) in enumerate(names):
            x = 28 + i * 194
            draw.rounded_rectangle((x, 63, x + 174, 146), radius=12, fill=c['panel'], outline=c['teal'] if i == active else c['line'], width=2 if i == active else 1)
            draw.text((x + 15, 76), name, fill=c['teal'] if i == active else c['text'], font=font(18, True))
            draw.text((x + 15, 107), label, fill=c['muted'], font=font(13))
            if i < 5: draw.line((x + 174, 105, x + 194, 105), fill=c['line'], width=2)
        px = 52 + (n / 71) * 1092
        draw.line((52, 160, 1144, 160), fill=c['line'], width=2)
        draw.line((52, 160, px, 160), fill=c['teal'], width=2)
        draw.ellipse((px - 4, 156, px + 4, 164), fill=c['teal'])
        draw.text((29, 178), 'Illustrated workflow · This animation is not a live CI or health indicator.', fill=c['muted'], font=font(14))
        if palette is None:
            palette = im.quantize(colors=96, method=Image.Quantize.MEDIANCUT)
        frames.append(im.quantize(palette=palette, dither=Image.Dither.NONE))
    frames[0].save(OUT / 'delivery-flow.gif', save_all=True, append_images=frames[1:], duration=90, loop=0, optimize=True, disposal=1)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for theme in THEMES:
        hero(theme)
        architecture(theme)
        stack(theme)
    flow()
    for path in sorted(OUT.glob('*')):
        if path.is_file(): print(path.name, path.stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
