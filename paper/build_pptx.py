"""Build a clean white-dominant 10-slide 16:9 deck with restrained color accents."""

from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

REPO_ROOT = Path(__file__).resolve().parent.parent
ARCH_PNG = REPO_ROOT / "paper" / "architecture.png"
SEC_PNG = REPO_ROOT / "results" / "security_comparison.png"
LAT_PNG = REPO_ROOT / "results" / "latency_scaling.png"
UI_PNG = REPO_ROOT / "paper" / "ui_preview.png"
OUT_PPTX = REPO_ROOT / "Presentation_F1D02410052_v2.pptx"

# Dominant White + Restrained Semantic Accents (Deep Emerald + Muted Crimson)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
TINT_NEUTRAL = RGBColor(0xF7, 0xF9, 0xF8)
TINT_GREEN = RGBColor(0xF1, 0xF8, 0xF4)
TINT_RED = RGBColor(0xFD, 0xF3, 0xF3)
LINE = RGBColor(0xDE, 0xE2, 0xDF)
INK = RGBColor(0x16, 0x1A, 0x18)
MUTED = RGBColor(0x56, 0x5E, 0x59)

GREEN = RGBColor(0x14, 0x7A, 0x4B)
GREEN_LINE = RGBColor(0xB8, 0xDE, 0xCA)
RED = RGBColor(0xB9, 0x1C, 0x1C)
RED_LINE = RGBColor(0xF0, 0xC2, 0xC2)
BLUE = RGBColor(0x1D, 0x4E, 0xD8)

FONT_SANS = "Segoe UI"
FONT_MONO = "Consolas"


def set_white_bg(slide) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = WHITE


def add_line(slide, left: float, top: float, width: float, height: float = 0.015, color: RGBColor = LINE):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def add_box(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    fill_color: RGBColor = WHITE,
    line_color: RGBColor = LINE,
    line_pt: float = 0.75,
):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    shape.line.color.rgb = line_color
    shape.line.width = Pt(line_pt)
    shape.shadow.inherit = False
    return shape


def add_text(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    size: float = 15,
    bold: bool = False,
    italic: bool = False,
    color: RGBColor = INK,
    font: str = FONT_SANS,
    align=PP_ALIGN.LEFT,
    valign=MSO_ANCHOR.TOP,
    line_spacing: float = 1.2,
):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.02)
    tf.margin_right = Inches(0.02)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)

    for idx, line in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        r = p.add_run()
        r.text = line
        r.font.name = font
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.italic = italic
        r.font.color.rgb = color
    return tb


def add_points(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    items: list[tuple[str, str]],
    size: float = 15.5,
    space_after: float = 14,
    bullet_color: RGBColor = GREEN,
):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.02)
    tf.margin_right = Inches(0.02)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)

    for idx, (lead, body) in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(space_after)
        p.line_spacing = 1.25

        r_b = p.add_run()
        r_b.text = "-  "
        r_b.font.name = FONT_SANS
        r_b.font.size = Pt(size)
        r_b.font.bold = True
        r_b.font.color.rgb = bullet_color

        if lead:
            r1 = p.add_run()
            r1.text = lead + " "
            r1.font.name = FONT_SANS
            r1.font.size = Pt(size)
            r1.font.bold = True
            r1.font.color.rgb = INK

        r2 = p.add_run()
        r2.text = body
        r2.font.name = FONT_SANS
        r2.font.size = Pt(size)
        r2.font.color.rgb = MUTED if lead else INK
    return tb


def add_header(slide, tag: str, title: str, num: int, total: int = 10) -> None:
    set_white_bg(slide)
    add_line(slide, 0, 0, 13.333, 0.06, GREEN)
    add_text(slide, 0.80, 0.42, 6.0, 0.28, tag.upper(), size=10.5, bold=True, color=GREEN, font=FONT_MONO)
    add_text(slide, 0.80, 0.72, 11.7, 0.56, title, size=26, bold=True, color=INK)
    add_line(slide, 0.80, 1.38, 11.73, 0.015, LINE)

    add_line(slide, 0.80, 6.96, 11.73, 0.01, LINE)
    add_text(
        slide,
        0.80,
        7.05,
        9.0,
        0.28,
        "Offline Token Authentication Lab  |  I Kadek Mahesa Permana Putra (F1D02410052)",
        size=9.5,
        color=MUTED,
    )
    add_text(
        slide,
        11.2,
        7.05,
        1.33,
        0.28,
        f"{num} / {total}",
        size=9.5,
        bold=True,
        color=GREEN,
        font=FONT_MONO,
        align=PP_ALIGN.RIGHT,
    )


def set_notes(slide, text: str) -> None:
    slide.notes_slide.notes_text_frame.text = text


def build_deck() -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # =========================================================================
    # SLIDE 1: COVER (DOMINANT WHITE + EMERALD ACCENT)
    # =========================================================================
    s1 = prs.slides.add_slide(blank)
    set_white_bg(s1)
    add_line(s1, 0, 0, 0.14, 7.5, GREEN)
    add_line(s1, 0.85, 0.92, 1.10, 0.05, GREEN)

    add_text(
        s1,
        0.85,
        1.16,
        10.0,
        0.35,
        "FINAL PROJECT  |  CRYPTOGRAPHY AND INFORMATION SECURITY (MKL1304132)",
        size=11,
        bold=True,
        color=GREEN,
        font=FONT_MONO,
    )
    add_text(
        s1,
        0.85,
        1.75,
        11.4,
        1.90,
        "Analysis of State Rollback Attacks on\nOffline Token Authentication\nUsing HMAC-SHA-256",
        size=36,
        bold=True,
        color=INK,
        line_spacing=1.14,
    )
    add_text(
        s1,
        0.85,
        3.85,
        10.8,
        0.55,
        "AES-256-GCM   |   HMAC-SHA-256 (EtM)   |   SHA-256 Hash Chain   |   Trusted Counter",
        size=13,
        color=MUTED,
        font=FONT_MONO,
    )

    add_line(s1, 0.85, 4.90, 11.68, 0.015, LINE)

    add_text(s1, 0.85, 5.20, 4.4, 0.28, "PRESENTER", size=10, bold=True, color=GREEN, font=FONT_MONO)
    add_text(s1, 0.85, 5.52, 4.8, 0.70, "I Kadek Mahesa Permana Putra\nF1D02410052", size=15, bold=True, color=INK)

    add_text(s1, 5.85, 5.20, 3.8, 0.28, "INSTITUTION", size=10, bold=True, color=GREEN, font=FONT_MONO)
    add_text(s1, 5.85, 5.52, 4.0, 0.70, "Informatics Engineering\nUniversity of Mataram", size=15, color=INK)

    add_text(s1, 9.65, 5.20, 3.0, 0.28, "REPOSITORY", size=10, bold=True, color=GREEN, font=FONT_MONO)
    add_text(s1, 9.65, 5.52, 3.0, 0.70, "github.com/Vuxyn/\noffline-token-lab (v1.0.0)", size=12.5, color=INK, font=FONT_MONO)

    set_notes(
        s1,
        "Introduce yourself (name, NIM, University of Mataram) and state the project goal: "
        "analyzing how state rollback attacks break offline token authentication and evaluating a defense.",
    )

    # =========================================================================
    # SLIDE 2: BACKGROUND & PROBLEM
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    add_header(s2, "01 / Background & Problem", "Why Token Cryptography Alone Fails Offline", 2)

    add_text(s2, 0.80, 1.75, 5.2, 0.35, "Core Problem", size=17, bold=True, color=INK)
    add_points(
        s2,
        0.80,
        2.25,
        5.3,
        4.2,
        [
            ("Offline verification:", "Prepaid meters and IoT devices validate tokens with no server."),
            ("Auth != Single-Use:", "HMAC and AES-GCM verify authenticity, not prior consumption."),
            ("Vulnerable local state:", "Rewinding local storage erases used-token records -> double-spend."),
        ],
        size=15.5,
        space_after=20,
        bullet_color=GREEN,
    )

    add_line(s2, 6.45, 1.75, 0.015, 4.80, LINE)

    add_text(s2, 6.85, 1.75, 5.5, 0.35, "State Rollback Attack Flow", size=17, bold=True, color=RED)
    steps = [
        ("01", "Dump local storage at v1", False),
        ("02", "Redeem Token #2 (+125 kWh) -> state reaches v2", False),
        ("03", "Flash v1 backup back -> Token #2 record disappears", True),
        ("04", "Replay Token #2 -> HMAC passes again (2x credit)", True),
    ]
    y = 2.30
    for idx_s, text_s, is_danger in steps:
        add_box(s2, 6.85, y, 5.68, 0.88, TINT_RED if is_danger else WHITE, RED_LINE if is_danger else LINE, 0.9)
        if is_danger:
            add_line(s2, 6.85, y, 0.06, 0.88, RED)
        add_text(s2, 7.08, y + 0.24, 0.55, 0.36, idx_s, size=14, bold=True, color=RED if is_danger else GREEN, font=FONT_MONO)
        add_text(s2, 7.68, y + 0.25, 4.68, 0.42, text_s, size=14, bold=(idx_s == "04"), color=RED if idx_s == "04" else INK)
        y += 1.06

    set_notes(
        s2,
        "Explain offline verification, why HMAC/AES-GCM only prove authenticity (not single-use), "
        "and walk through the 4 rollback steps on the right leading to double-spend.",
    )

    # =========================================================================
    # SLIDE 3: OBJECTIVES & THREAT MODEL
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    add_header(s3, "02 / Objectives & Threat Model", "Security Goals and Controlled A/B Setup", 3)

    goals = [
        ("G1  Authenticity", "Accept only valid tokens bound to this device_id."),
        ("G2  Single-Use", "Accept every valid token at most once."),
        ("G3  State Integrity", "Catch storage rollback or local edits before crediting."),
    ]
    for i, (g_t, g_d) in enumerate(goals):
        x = 0.80 + i * 3.98
        add_box(s3, x, 1.72, 3.76, 1.35, TINT_GREEN, GREEN_LINE, 0.9)
        add_line(s3, x, 1.72, 3.76, 0.05, GREEN)
        add_text(s3, x + 0.22, 1.92, 3.3, 0.35, g_t, size=15, bold=True, color=GREEN)
        add_text(s3, x + 0.22, 2.32, 3.3, 0.65, g_d, size=13, color=INK)

    add_text(s3, 0.80, 3.45, 5.4, 0.35, "Attacker Capabilities [1], [5], [6]", size=16.5, bold=True, color=RED)
    add_points(
        s3,
        0.80,
        3.95,
        5.5,
        2.7,
        [
            ("Token attacks:", "Replay, bit-flip, wrong key, wrong device."),
            ("Storage rollback:", "Restore older local_state.json snapshot."),
            ("Local tampering:", "Edit balance directly on disk."),
            ("Power cut:", "Interrupt device mid-commit."),
        ],
        size=14.5,
        space_after=12,
        bullet_color=RED,
    )

    add_line(s3, 6.55, 3.45, 0.015, 3.15, LINE)

    add_text(s3, 6.95, 3.45, 5.5, 0.35, "Assumptions & A/B Isolation", size=16.5, bold=True, color=GREEN)
    add_points(
        s3,
        6.95,
        3.95,
        5.55,
        2.7,
        [
            ("Secret keys:", "Distinct 256-bit K_AES and K_HMAC."),
            ("Trust anchor:", "Protected counter cannot be silently rewound [4]."),
            ("Controlled A/B:", "Same token crypto; only state protection differs."),
        ],
        size=14.5,
        space_after=14,
        bullet_color=GREEN,
    )

    set_notes(
        s3,
        "State G1-G3, summarize attacker capabilities grounded in Safkhani (2022), Keshavarzi (2025), "
        "and Han (2025), and highlight the fair A/B design isolating state protection.",
    )

    # =========================================================================
    # SLIDE 4: SYSTEM ARCHITECTURE
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    add_header(s4, "03 / System Architecture", "Basic vs Protected Offline Validator", 4)

    if ARCH_PNG.exists():
        s4.shapes.add_picture(str(ARCH_PNG), Inches(2.15), Inches(1.58), height=Inches(3.25))

    add_line(s4, 0.80, 5.02, 11.73, 0.012, LINE)

    add_text(s4, 0.80, 5.22, 5.5, 0.34, "Basic Validator (Baseline)", size=16, bold=True, color=RED)
    add_points(
        s4,
        0.80,
        5.62,
        5.5,
        1.2,
        [
            ("Storage:", "Single local_state.json (1 atomic fsync write)."),
            ("Gap:", "No hash chain and no external counter."),
        ],
        size=13.5,
        space_after=8,
        bullet_color=RED,
    )

    add_line(s4, 6.55, 5.20, 0.015, 1.50, LINE)

    add_text(s4, 6.95, 5.22, 5.5, 0.34, "Protected Validator (Proposed)", size=16, bold=True, color=GREEN)
    add_points(
        s4,
        6.95,
        5.62,
        5.55,
        1.2,
        [
            ("Dual layer:", "SHA-256 hash chain + separate Trusted Counter (2 fsync)."),
            ("Crash safe:", "Roll-forward recovery handles mid-commit power cuts."),
        ],
        size=13.5,
        space_after=8,
        bullet_color=GREEN,
    )

    set_notes(
        s4,
        "Walk through Fig. 1: both validators share Encrypt-then-MAC verification. "
        "Basic uses one local file; Protected adds SHA-256 hash chaining, a separate Trusted Counter, "
        "and roll-forward recovery.",
    )

    # =========================================================================
    # SLIDE 5: CRYPTOGRAPHIC DESIGN & RATIONALE
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    add_header(s5, "04 / Cryptographic Design", "Component Choices and Literature Rationale", 5)

    items = [
        ("1. AES-256-GCM", "96-bit CSPRNG nonce + AAD (device_id, token_id)", "Fast AEAD on constrained IoT hardware (Feroz Khan et al., 2023 [3])."),
        ("2. HMAC-SHA-256 (EtM)", "Separate 256-bit K_HMAC, constant-time verify", "Adds key commitment; rejects forgeries pre-decryption (Bellare & Hoang, 2022 [2])."),
        ("3. SHA-256 Hash Chain", "head_i = SHA-256(head_{i-1} || ctr || id || bal)", "100% local tamper detection without blockchain cost (Suwarno et al., 2026 [8])."),
        ("4. Trusted Counter + fsync", "Separate (version, head) + roll-forward recovery", "Stops rollback & mid-commit corruption (Fukami [4]; Keshavarzi [5]; Han [6])."),
    ]

    y = 1.72
    for name, spec, why in items:
        add_box(s5, 0.80, y, 11.73, 1.12, WHITE, LINE, 0.8)
        add_line(s5, 0.80, y, 0.06, 1.12, GREEN)
        add_text(s5, 1.08, y + 0.16, 3.4, 0.36, name, size=15.5, bold=True, color=GREEN)
        add_text(s5, 1.08, y + 0.56, 3.6, 0.36, spec, size=11, color=MUTED, font=FONT_MONO)
        add_line(s5, 4.88, y + 0.18, 0.012, 0.76, LINE)
        add_text(s5, 5.12, y + 0.28, 7.18, 0.65, why, size=13.5, color=INK)
        y += 1.26

    set_notes(
        s5,
        "Explain why each mechanism was chosen using verified 2022-2026 citations: "
        "AES-GCM [3], outer key-separated HMAC [2], SHA-256 hash chain [8], and Trusted Counter + fsync recovery [4]-[6].",
    )

    # =========================================================================
    # SLIDE 6: LIVE DEMO
    # =========================================================================
    s6 = prs.slides.add_slide(blank)
    add_header(s6, "05 / Live Demo", "Prepaid Electricity Meter Simulator", 6)

    add_box(s6, 0.80, 1.68, 5.35, 5.00, WHITE, LINE, 0.8)
    if UI_PNG.exists():
        s6.shapes.add_picture(str(UI_PNG), Inches(0.98), Inches(1.88), width=Inches(4.98))

    add_text(s6, 6.60, 1.68, 5.9, 0.35, "python run_demo.py", size=13.5, bold=True, color=GREEN, font=FONT_MONO)

    add_box(s6, 6.60, 2.18, 5.93, 2.08, TINT_RED, RED_LINE, 0.8)
    add_line(s6, 6.60, 2.18, 0.06, 2.08, RED)
    add_text(s6, 6.84, 2.30, 5.4, 0.34, "Phase A: Basic Mode (Vulnerable)", size=15.5, bold=True, color=RED)
    add_points(
        s6,
        6.84,
        2.70,
        5.5,
        1.48,
        [
            ("Generate Token -> ENTER:", "+100 kWh accepted; auto-drains."),
            ("Simulasi Rollback -> ENTER:", "Rewinds v1 -> v0; replays token."),
            ("Outcome:", "Accepted again -> KELUAR = 200 kWh."),
        ],
        size=13.2,
        space_after=6,
        bullet_color=RED,
    )

    add_box(s6, 6.60, 4.50, 5.93, 2.18, TINT_GREEN, GREEN_LINE, 0.8)
    add_line(s6, 6.60, 4.50, 0.06, 2.18, GREEN)
    add_text(s6, 6.84, 4.62, 5.4, 0.34, "Phase B: Protected Mode (Defended)", size=15.5, bold=True, color=GREEN)
    add_points(
        s6,
        6.84,
        5.02,
        5.5,
        1.55,
        [
            ("Generate Token -> ENTER:", "+100 kWh (MEMORI v1 / SE v1)."),
            ("Simulasi Rollback:", "v0 != SE v1 triggers immediate alarm."),
            ("Press ENTER:", "Blocked (ROLLBACK TERDETEKSI); KELUAR = 100 kWh."),
        ],
        size=13.2,
        space_after=6,
        bullet_color=GREEN,
    )

    set_notes(
        s6,
        "Alt+Tab to browser at http://127.0.0.1:8000. Clarify Simulasi Rollback simulates an attacker "
        "restoring flash memory. Show Basic accepting replay (200 kWh from 1 token), then switch to Protected "
        "and show immediate ROLLBACK TERDETEKSI block.",
    )

    # =========================================================================
    # SLIDE 7: SECURITY RESULTS
    # =========================================================================
    s7 = prs.slides.add_slide(blank)
    add_header(s7, "06 / Security Results", "Evaluation Across T01-T10 & 29 Automated Tests", 7)

    kpis = [
        ("29 / 29", "Pytest Passed\n(FIPS / RFC / NIST)", GREEN, TINT_GREEN, GREEN_LINE),
        ("100% -> 0%", "Replay Acceptance\n(Basic vs Protected)", RED, TINT_RED, RED_LINE),
        ("0% -> 100%", "Rollback & Tamper\nDetection Rate", GREEN, TINT_GREEN, GREEN_LINE),
        ("10 / 10", "Mid-Commit Crash\nRecovery (0% FPR)", GREEN, TINT_GREEN, GREEN_LINE),
    ]
    for i, (val, lbl, col, bg_c, ln_c) in enumerate(kpis):
        x = 0.80 + i * 2.98
        add_box(s7, x, 1.65, 2.78, 1.15, bg_c, ln_c, 0.8)
        add_line(s7, x, 1.65, 2.78, 0.05, col)
        add_text(s7, x + 0.10, 1.78, 2.58, 0.44, val, size=22, bold=True, color=col, font=FONT_MONO, align=PP_ALIGN.CENTER)
        add_text(s7, x + 0.10, 2.26, 2.58, 0.46, lbl, size=10.5, color=MUTED, align=PP_ALIGN.CENTER)

    if SEC_PNG.exists():
        s7.shapes.add_picture(str(SEC_PNG), Inches(0.80), Inches(3.05), width=Inches(6.35))

    add_text(s7, 7.50, 3.10, 5.0, 0.35, "Key Findings", size=16.5, bold=True, color=INK)
    add_points(
        s7,
        7.50,
        3.58,
        5.0,
        3.1,
        [
            ("T01-T05 (no rollback):", "Both block 100% of direct replays, tampering, wrong key/device."),
            ("T06-T07 (rollback):", "Basic 100% RAR; Protected 100% RDR (matches Byeon [7])."),
            ("T08 (local edit):", "Protected detects 20/20 edits (matches Suwarno et al. [8])."),
            ("T10 (crash):", "10/10 mid-commit crashes recovered cleanly [6]."),
        ],
        size=13.5,
        space_after=11,
        bullet_color=GREEN,
    )

    set_notes(
        s7,
        "Highlight 29/29 passing tests with official standard vectors. Without rollback both match; "
        "under rollback and local edits Protected detects 100%, aligning with Byeon (2026) and Suwarno et al. (2026).",
    )

    # =========================================================================
    # SLIDE 8: PERFORMANCE & OVERHEAD
    # =========================================================================
    s8 = prs.slides.add_slide(blank)
    add_header(s8, "07 / Performance & Overhead", "Disk Sync Dominates Cost, Not Cryptography", 8)

    if LAT_PNG.exists():
        s8.shapes.add_picture(str(LAT_PNG), Inches(0.80), Inches(1.68), width=Inches(6.35))

    add_box(s8, 0.80, 5.65, 6.35, 1.00, TINT_GREEN, GREEN_LINE, 0.8)
    add_line(s8, 0.80, 5.65, 0.06, 1.00, GREEN)
    add_text(
        s8,
        1.04,
        5.78,
        5.90,
        0.76,
        "Pure crypto = 0.0103 ms (<0.1% of latency).\n2x end-to-end jump (12.89 -> 25.27 ms) is from 2x fsync [6].",
        size=12.5,
        bold=True,
        color=GREEN,
        line_spacing=1.25,
    )

    add_text(s8, 7.55, 1.68, 5.0, 0.35, "100-Tx Durability Benchmark", size=16.5, bold=True, color=INK)

    rows = [
        ("Mean latency (fsync)", "12.89 ms", "25.27 ms"),
        ("Throughput", "77.3 tx/s", "39.5 tx/s"),
        ("Pure crypto (0 B)", "0.0103 ms", "0.0103 ms"),
        ("Pure crypto (4 KB)", "0.0176 ms", "0.0176 ms"),
        ("Peak Python RAM", "0.185 MB", "0.227 MB"),
        ("Storage / tx", "109.92 B", "270.94 B"),
        ("Durable writes / tx", "1.0", "2.0"),
    ]
    add_line(s8, 7.55, 2.18, 4.98, 0.02, INK)
    add_text(s8, 7.60, 2.25, 2.35, 0.28, "Metric", size=11.5, bold=True, color=INK)
    add_text(s8, 10.05, 2.25, 1.15, 0.28, "Basic", size=11.5, bold=True, color=MUTED, align=PP_ALIGN.RIGHT)
    add_text(s8, 11.30, 2.25, 1.18, 0.28, "Protected", size=11.5, bold=True, color=GREEN, align=PP_ALIGN.RIGHT)
    add_line(s8, 7.55, 2.58, 4.98, 0.012, INK)

    ry = 2.66
    for metric, v_b, v_p in rows:
        add_text(s8, 7.60, ry, 2.35, 0.28, metric, size=11.5, color=INK)
        add_text(s8, 10.05, ry, 1.15, 0.28, v_b, size=11.5, color=MUTED, font=FONT_MONO, align=PP_ALIGN.RIGHT)
        add_text(s8, 11.30, ry, 1.18, 0.28, v_p, size=11.5, bold=True, color=GREEN, font=FONT_MONO, align=PP_ALIGN.RIGHT)
        add_line(s8, 7.55, ry + 0.34, 4.98, 0.01, LINE)
        ry += 0.39

    add_text(
        s8,
        7.55,
        5.58,
        4.98,
        1.05,
        "Storage check: +146.5% (1:2.46) tracks Suwarno et al. [8] (+135.02%, 1:2.35); extra ~11.5% is prev_head + 164 B counter.",
        size=11.5,
        italic=True,
        color=MUTED,
        line_spacing=1.25,
    )

    set_notes(
        s8,
        "Emphasize pure crypto is 0.0103 ms (<0.1%). Latency stays flat 0 B to 4 KB and doubles strictly "
        "due to the second fsync write (Han 2025). Storage overhead (+146.5%) closely tracks Suwarno et al. (2026) (+135.02%).",
    )

    # =========================================================================
    # SLIDE 9: HARDWARE REALITY, LIMITATIONS & FUTURE WORK
    # =========================================================================
    s9 = prs.slides.add_slide(blank)
    add_header(s9, "08 / Discussion & Limitations", "Hardware Reality, Limits, and Next Steps", 9)

    add_text(s9, 0.80, 1.75, 5.5, 0.35, "Why Both Layers Matter", size=17, bold=True, color=GREEN)
    add_points(
        s9,
        0.80,
        2.25,
        5.5,
        4.3,
        [
            ("Hash chain alone:", "Catches edits, but whole-file rollback stays valid."),
            ("Hardware counters:", "eMMC RPMB / SE / TPM hold only tens of bytes [4], [5]."),
            ("32-byte compression:", "Hash chain compresses full ledger into one state_head."),
            ("Higher attack cost:", "Shifts attack from cheap flash cloning to silicon tampering."),
        ],
        size=14.5,
        space_after=16,
        bullet_color=GREEN,
    )

    add_line(s9, 6.55, 1.75, 0.015, 4.85, LINE)

    add_text(s9, 6.95, 1.75, 5.5, 0.35, "Limitations", size=17, bold=True, color=RED)
    add_points(
        s9,
        6.95,
        2.22,
        5.55,
        1.85,
        [
            ("Simulated counter:", "Second file on same Windows host (lab prototype)."),
            ("Linear ledger:", "Grows ~271 B/tx without pruning [8]."),
        ],
        size=14.5,
        space_after=12,
        bullet_color=RED,
    )

    add_line(s9, 6.95, 4.15, 5.55, 0.012, LINE)

    add_text(s9, 6.95, 4.40, 5.5, 0.35, "Future Work", size=17, bold=True, color=BLUE)
    add_points(
        s9,
        6.95,
        4.88,
        5.55,
        1.85,
        [
            ("Hardware anchor:", "Bind counter to real eMMC RPMB or TPM."),
            ("Pruning & MCU:", "Signed checkpoint pruning + ESP32 / Cortex-M port."),
        ],
        size=14.5,
        space_after=12,
        bullet_color=BLUE,
    )

    set_notes(
        s9,
        "Explain why Hash Chain + tiny hardware counter complement each other and raise physical attack cost "
        "far above prepaid credit value. Honestly state the two lab limitations and outline future work.",
    )

    # =========================================================================
    # SLIDE 10: CONCLUSION & Q&A (DOMINANT WHITE + EMERALD ACCENTS)
    # =========================================================================
    s10 = prs.slides.add_slide(blank)
    add_header(s10, "09 / Conclusion", "Key Takeaways", 10)

    takeaways = [
        ("01", "Token crypto alone fails under rollback", "AES-256-GCM + HMAC-SHA-256 suffer 100% RAR if local storage is rewound.", RED, TINT_RED, RED_LINE),
        ("02", "Hash Chain + Trusted Counter closes the gap", "100% rollback & tamper detection, 10/10 crash recovery, 0% false positives.", GREEN, TINT_GREEN, GREEN_LINE),
        ("03", "Real cost is disk sync, not crypto", "0.0103 ms crypto vs +12.38 ms extra fsync and +161 B/tx ledger storage.", BLUE, TINT_NEUTRAL, LINE),
    ]

    y = 1.85
    for num, head, sub, col, bg_c, ln_c in takeaways:
        add_box(s10, 0.80, y, 11.73, 1.12, bg_c, ln_c, 0.8)
        add_line(s10, 0.80, y, 0.06, 1.12, col)
        add_text(s10, 1.08, y + 0.28, 0.65, 0.50, num, size=20, bold=True, color=col, font=FONT_MONO)
        add_text(s10, 1.88, y + 0.16, 10.3, 0.36, head, size=16.5, bold=True, color=INK)
        add_text(s10, 1.88, y + 0.58, 10.3, 0.38, sub, size=13.5, color=MUTED)
        y += 1.32

    add_text(s10, 0.80, 6.00, 6.5, 0.50, "Thank you. Questions & Discussion", size=21, bold=True, color=INK)
    add_text(
        s10,
        7.30,
        6.02,
        5.23,
        0.55,
        "https://github.com/Vuxyn/offline-token-lab\nRelease Tag: v1.0.0  |  F1D02410052",
        size=11.5,
        color=GREEN,
        font=FONT_MONO,
        align=PP_ALIGN.RIGHT,
    )

    set_notes(
        s10,
        "Deliver the 3 concise takeaways, point to GitHub tag v1.0.0, and open the floor for Q&A.",
    )

    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT_PPTX
    prs.save(str(out_path))
    print(f"Generated {out_path} ({out_path.stat().st_size} bytes, {len(prs.slides)} slides)")


if __name__ == "__main__":
    build_deck()
