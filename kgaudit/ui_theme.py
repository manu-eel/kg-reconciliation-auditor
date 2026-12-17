"""Look and feel: dark aurora background, glass panels, gradient accents.
Accessibility: text/background pairs are >= 4.5:1, the background animation stops for
prefers-reduced-motion, there are visible focus rings, and the layout is responsive."""
import gradio as gr

HEAD = """
<meta name="theme-color" content="#050b18">
<meta name="description" content="Audit and discover Wikidata and Data Commons IDs for Indian villages across Wikidata and Wikipedia.">
<script>
(function(){var u=new URL(location.href);
if(u.searchParams.get('__theme')!=='dark'){u.searchParams.set('__theme','dark');location.replace(u.toString());}})();
</script>
"""

CSS = """
:root{--kg-bg:#050b18;--kg-text:#e8eef9;--kg-muted:#a9b8cf;--kg-cyan:#22d3ee;--kg-violet:#a78bfa;
--kg-green:#34d399;--kg-amber:#fbbf24;--kg-red:#f87171;--kg-border:rgba(148,163,184,.20);--kg-glass:rgba(10,18,36,.62)}
html{background:var(--kg-bg)}
body,body.dark{background:transparent}

/* ---------- aurora background (pure CSS, GPU transform only) ---------- */
body::before{content:"";position:fixed;inset:-25%;z-index:-2;pointer-events:none;
  background:
   radial-gradient(38% 38% at 18% 22%,rgba(34,211,238,.40),transparent 62%),
   radial-gradient(34% 34% at 82% 18%,rgba(139,92,246,.44),transparent 62%),
   radial-gradient(42% 42% at 72% 86%,rgba(16,185,129,.28),transparent 62%),
   radial-gradient(30% 30% at 8% 88%,rgba(244,114,182,.24),transparent 62%);
  filter:blur(36px);animation:kg-drift 30s ease-in-out infinite alternate;will-change:transform}
body::after{content:"";position:fixed;inset:0;z-index:-1;pointer-events:none;
  background-image:linear-gradient(rgba(148,163,184,.06) 1px,transparent 1px),linear-gradient(90deg,rgba(148,163,184,.06) 1px,transparent 1px);
  background-size:46px 46px;-webkit-mask-image:radial-gradient(ellipse at 50% 30%,#000 25%,transparent 75%);mask-image:radial-gradient(ellipse at 50% 30%,#000 25%,transparent 75%)}
@keyframes kg-drift{0%{transform:translate3d(-2%,2%,0) scale(1) rotate(0deg)}100%{transform:translate3d(3%,-4%,0) scale(1.12) rotate(4deg)}}
@media (prefers-reduced-motion:reduce){body::before{animation:none}.kg-kpi,.kg-step{transition:none}}

/* ---------- page frame ---------- */
.gradio-container.gradio-container{max-width:1240px;margin:0 auto;color:var(--kg-text)}
.gradio-container .block,.gradio-container .form{backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px)}
footer{opacity:.75}
:focus-visible{outline:2px solid var(--kg-cyan);outline-offset:2px}

/* ---------- hero ---------- */
.kg-hero{position:relative;overflow:hidden;padding:34px 34px 26px;border-radius:24px;margin:6px 0 18px;
  border:1px solid var(--kg-border);background:linear-gradient(135deg,rgba(15,28,56,.82),rgba(20,16,52,.72));
  box-shadow:0 20px 60px -20px rgba(34,211,238,.35),inset 0 1px 0 rgba(255,255,255,.06)}
.kg-hero::after{content:"";position:absolute;right:-80px;top:-80px;width:320px;height:320px;border-radius:50%;
  background:radial-gradient(circle,rgba(167,139,250,.35),transparent 65%);pointer-events:none}
.kg-eyebrow{display:inline-flex;align-items:center;gap:8px;padding:5px 12px;border-radius:999px;font-size:12px;
  letter-spacing:.08em;text-transform:uppercase;font-weight:700;color:#bff4ff;background:rgba(34,211,238,.12);border:1px solid rgba(34,211,238,.35)}
.kg-eyebrow .dot{width:8px;height:8px;border-radius:50%;background:var(--kg-green);box-shadow:0 0 0 4px rgba(52,211,153,.2)}
.kg-hero h1{margin:14px 0 10px;font-size:clamp(1.7rem,4.2vw,3rem);line-height:1.08;font-weight:800;letter-spacing:-.02em;color:#fff}
.kg-hero h1 .grad{background:linear-gradient(90deg,#67e8f9,#a78bfa 60%,#f0abfc);-webkit-background-clip:text;background-clip:text;color:transparent}
.kg-hero p.lead{margin:0 0 18px;max-width:760px;font-size:1.05rem;line-height:1.55;color:var(--kg-muted)}
.kg-steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;position:relative;z-index:1}
.kg-step{display:flex;gap:12px;align-items:flex-start;padding:14px;border-radius:16px;background:rgba(255,255,255,.04);
  border:1px solid var(--kg-border);transition:transform .2s,border-color .2s}
.kg-step:hover{transform:translateY(-2px);border-color:rgba(34,211,238,.5)}
.kg-step b.n{flex:none;width:30px;height:30px;border-radius:10px;display:grid;place-items:center;font-size:14px;color:#04121f;
  background:linear-gradient(135deg,#67e8f9,#a78bfa)}
.kg-step strong{display:block;color:#fff;font-size:.95rem}.kg-step span{color:var(--kg-muted);font-size:.85rem;line-height:1.4}

/* ---------- KPI cards ---------- */
.kg-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(104px,1fr));gap:10px}
.kg-kpi{position:relative;padding:16px 14px 14px;border-radius:16px;text-align:left;background:var(--kg-glass);
  border:1px solid var(--kg-border);overflow:hidden;transition:transform .2s,box-shadow .2s}
.kg-kpi::before{content:"";position:absolute;left:0;top:0;right:0;height:3px;background:var(--c)}
.kg-kpi:hover{transform:translateY(-3px);box-shadow:0 14px 30px -14px var(--c)}
.kg-kpi .t{font-size:11px;letter-spacing:.12em;font-weight:700;color:var(--kg-muted)}
.kg-kpi .v{font-size:clamp(1.5rem,2.6vw,2rem);font-weight:800;line-height:1.15;color:var(--c)}
.kg-kpi .s{font-size:12px;color:var(--kg-muted)}

/* ---------- status pill + result card ---------- */
.kg-pill{display:inline-flex;align-items:center;gap:8px;padding:8px 14px;border-radius:12px;font-weight:600;font-size:.92rem;
  color:var(--c);background:color-mix(in srgb,var(--c) 12%,transparent);border:1px solid color-mix(in srgb,var(--c) 40%,transparent)}
.kg-card{padding:20px;border-radius:18px;background:var(--kg-glass);border:1px solid var(--kg-border);color:var(--kg-text)}
.kg-card a{color:#7dd3fc;text-decoration:underline;text-underline-offset:3px}
.kg-card .big{font-size:1.6rem;font-weight:800;color:var(--c)}
.kg-bar{height:8px;border-radius:999px;background:rgba(148,163,184,.2);overflow:hidden;margin:10px 0 14px}
.kg-bar>i{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,var(--c),#a78bfa)}
.kg-links{display:flex;flex-wrap:wrap;gap:8px}
.kg-links a{padding:4px 10px;border-radius:999px;border:1px solid var(--kg-border);background:rgba(255,255,255,.04);text-decoration:none;font-size:.85rem}
.kg-empty{padding:26px;text-align:center;color:var(--kg-muted);border:1px dashed var(--kg-border);border-radius:16px}

/* ---------- controls ---------- */
.gradio-container button.primary{box-shadow:0 8px 24px -10px rgba(79,70,229,.8);transition:transform .15s,filter .15s}
.gradio-container button.primary:hover{transform:translateY(-1px);filter:brightness(1.1)}
.gradio-container .tab-nav button.selected,.gradio-container button[role=tab][aria-selected=true]{color:#fff;border-bottom:2px solid var(--kg-cyan)}
.kg-foot{margin:22px 0 6px;text-align:center;font-size:.85rem;color:var(--kg-muted)}
.kg-foot a{color:#7dd3fc}

@media (max-width:640px){.kg-hero{padding:22px 18px}.kg-kpis{grid-template-columns:repeat(2,1fr)}}
"""

HERO = """
<header class="kg-hero">
  <div class="kg-eyebrow"><span class="dot"></span>Wikidata &middot; Wikipedia &middot; Data Commons</div>
  <h1>Knowledge Graph <span class="grad">Reconciliation</span> Command&nbsp;Center</h1>
  <p class="lead">Find, verify and repair Wikidata and Data Commons IDs for Indian villages. Every match is
  scored with evidence, and a failed lookup is reported as a failure, never as a wrong answer.</p>
  <div class="kg-steps">
    <div class="kg-step"><b class="n">1</b><div><strong>Discover</strong><span>Census/LGD codes, then Wikidata search in every language, then 21 Wikipedias.</span></div></div>
    <div class="kg-step"><b class="n">2</b><div><strong>Verify</strong><span>Checks name, type and the P131 location chain, not just text.</span></div></div>
    <div class="kg-step"><b class="n">3</b><div><strong>Score &amp; export</strong><span>Confidence per row, a repaired sheet, and a styled Excel report.</span></div></div>
  </div>
</header>
"""

FOOTER = """
<div class="kg-foot">Data from <a href="https://www.wikidata.org" target="_blank" rel="noopener">Wikidata</a> (CC0),
<a href="https://www.wikipedia.org" target="_blank" rel="noopener">Wikipedia</a> and
<a href="https://datacommons.org" target="_blank" rel="noopener">Data Commons</a>. Results are cached for up to 24 hours.</div>
"""


def build_theme():
    t = gr.themes.Base(
        primary_hue=gr.themes.colors.cyan, secondary_hue=gr.themes.colors.violet, neutral_hue=gr.themes.colors.slate,
        font=[gr.themes.GoogleFont("Inter"), "ui-sans-serif", "system-ui", "sans-serif"],
        font_mono=[gr.themes.GoogleFont("JetBrains Mono"), "ui-monospace", "monospace"],
        radius_size=gr.themes.sizes.radius_lg,
    )
    return t.set(
        body_background_fill_dark="transparent", body_text_color_dark="#e8eef9",
        block_background_fill_dark="rgba(10,18,36,.62)", block_border_color_dark="rgba(148,163,184,.20)",
        block_label_text_color_dark="#b7c5da", block_title_text_color_dark="#e8eef9",
        input_background_fill_dark="rgba(3,8,20,.55)", input_border_color_dark="rgba(148,163,184,.28)",
        button_primary_background_fill_dark="linear-gradient(135deg,#0e7490,#4f46e5)",
        button_primary_background_fill_hover_dark="linear-gradient(135deg,#0891b2,#6366f1)",
        button_primary_text_color_dark="#ffffff", button_primary_border_color_dark="transparent",
        button_secondary_background_fill_dark="rgba(148,163,184,.14)", button_secondary_text_color_dark="#e8eef9",
        table_even_background_fill_dark="rgba(10,18,36,.35)", table_odd_background_fill_dark="rgba(20,32,60,.45)",
        panel_background_fill_dark="rgba(10,18,36,.5)",
    )
