"""Generate an IEEE two-column Microsoft Word (.docx) version of the paper."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

from build_paper import find_browser

REPO_ROOT = Path(__file__).resolve().parent.parent
SVG_PATH = REPO_ROOT / "docs" / "architecture.svg"
ARCH_PNG_PATH = REPO_ROOT / "paper" / "architecture.png"
LATENCY_PNG_PATH = REPO_ROOT / "results" / "latency_scaling.png"
OUT_DOCX = REPO_ROOT / "FinalProject_F1D02410052.docx"


def render_svg_to_png(svg_path: Path, png_path: Path) -> None:
    """Render docs/architecture.svg (840x310) to a crisp 2x PNG via headless Chromium."""
    browser = find_browser()
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tmp:
        tmp.write(
            "<!DOCTYPE html><html><body style='margin:0;padding:0;background:#fff;overflow:hidden;'>"
            f"<img src='{svg_path.resolve().as_uri()}' style='display:block;width:840px;height:310px;' />"
            "</body></html>"
        )
        wrapper_path = Path(tmp.name)

    try:
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--force-device-scale-factor=2",
            "--window-size=840,310",
            "--hide-scrollbars",
            f"--screenshot={png_path}",
            wrapper_path.resolve().as_uri(),
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    finally:
        wrapper_path.unlink(missing_ok=True)


def set_section_columns(section, num_cols: int, space_twips: int = 317) -> None:
    sect_pr = section._sectPr
    cols = sect_pr.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        sect_pr.append(cols)
    cols.set(qn("w:num"), str(num_cols))
    cols.set(qn("w:space"), str(space_twips))
    cols.set(qn("w:equalWidth"), "1")


def set_cell_margins(cell, top: int = 28, bottom: int = 28, left: int = 45, right: int = 45) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def set_ieee_table_borders(table) -> None:
    """Apply clean IEEE horizontal-only rules (top, header-bottom, table-bottom)."""
    tbl_pr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
        '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
        '<w:left w:val="none"/>'
        '<w:right w:val="none"/>'
        '<w:insideH w:val="none"/>'
        '<w:insideV w:val="none"/>'
        "</w:tblBorders>"
    )
    tbl_pr.append(borders)

    # Bottom border under header row
    for cell in table.rows[0].cells:
        tc_pr = cell._tc.get_or_add_tcPr()
        tc_borders = parse_xml(
            f'<w:tcBorders {nsdecls("w")}>'
            '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
            "</w:tcBorders>"
        )
        tc_pr.append(tc_borders)


def style_run(
    run,
    size_pt: float = 9.0,
    bold: bool = False,
    italic: bool = False,
    font_name: str = "Times New Roman",
) -> None:
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = RGBColor(0x00, 0x00, 0x00)


def add_body_p(
    doc: Document,
    segments: list[tuple[str, dict]],
    indent: bool = True,
    space_after: float = 3.5,
    size_pt: float = 9.0,
    align=WD_ALIGN_PARAGRAPH.JUSTIFY,
):
    p = doc.add_paragraph()
    p.alignment = align
    pf = p.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(space_after)
    pf.line_spacing = 1.22
    if indent:
        pf.first_line_indent = Inches(0.14)
    for text, opts in segments:
        r = p.add_run(text)
        style_run(
            r,
            size_pt=opts.get("size", size_pt),
            bold=opts.get("bold", False),
            italic=opts.get("italic", False),
            font_name=opts.get("font", "Times New Roman"),
        )
        if opts.get("sub"):
            r.font.subscript = True
        if opts.get("sup"):
            r.font.superscript = True
    return p


def add_h2(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pf = p.paragraph_format
    pf.space_before = Pt(7)
    pf.space_after = Pt(3)
    pf.keep_with_next = True
    r = p.add_run(text.upper())
    style_run(r, size_pt=9.5, bold=False)


def add_h3(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    pf = p.paragraph_format
    pf.space_before = Pt(5)
    pf.space_after = Pt(2)
    pf.keep_with_next = True
    r = p.add_run(text)
    style_run(r, size_pt=9.0, italic=True)


def add_equation(doc: Document, eq_text: str, num: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pf = p.paragraph_format
    pf.space_before = Pt(2.5)
    pf.space_after = Pt(3.5)
    pf.line_spacing = 1.1
    r1 = p.add_run(eq_text)
    style_run(r1, size_pt=8.5, italic=True)
    r2 = p.add_run(f"   ({num})")
    style_run(r2, size_pt=8.5, italic=False)


def set_fixed_table_width(table, col_widths_in: list[float]) -> None:
    """Enforce exact fixed column widths in OOXML twips so tables never overflow narrow columns."""
    twips = [int(round(w * 1440)) for w in col_widths_in]
    total_twips = sum(twips)

    tbl_pr = table._tbl.tblPr
    for tag in ("w:tblW", "w:tblLayout"):
        old = tbl_pr.find(qn(tag))
        if old is not None:
            tbl_pr.remove(old)

    tbl_w = OxmlElement("w:tblW")
    tbl_w.set(qn("w:w"), str(total_twips))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_pr.append(tbl_w)

    tbl_layout = OxmlElement("w:tblLayout")
    tbl_layout.set(qn("w:type"), "fixed")
    tbl_pr.append(tbl_layout)

    tbl_grid = table._tbl.tblGrid
    if tbl_grid is not None:
        table._tbl.remove(tbl_grid)
    new_grid = OxmlElement("w:tblGrid")
    for w_tw in twips:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(w_tw))
        new_grid.append(gc)
    tbl_pr.addnext(new_grid)

    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            tc_pr = cell._tc.get_or_add_tcPr()
            old_w = tc_pr.find(qn("w:tcW"))
            if old_w is not None:
                tc_pr.remove(old_w)
            tc_w = OxmlElement("w:tcW")
            tc_w.set(qn("w:w"), str(twips[idx]))
            tc_w.set(qn("w:type"), "dxa")
            tc_pr.insert(0, tc_w)


def add_table_block(
    doc: Document,
    title_top: str,
    title_sub: str,
    headers: list[str],
    rows: list[list[str]],
    col_widths: list[float],
    alignments: list,
) -> None:
    pt = doc.add_paragraph()
    pt.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pt.paragraph_format.space_before = Pt(5)
    pt.paragraph_format.space_after = Pt(2)
    pt.paragraph_format.line_spacing = 1.08
    pt.paragraph_format.keep_with_next = True
    r_top = pt.add_run(title_top.upper() + "\n")
    style_run(r_top, size_pt=8.0)
    r_sub = pt.add_run(title_sub.upper())
    style_run(r_sub, size_pt=7.8)

    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl.autofit = False
    set_ieee_table_borders(tbl)
    set_fixed_table_width(tbl, col_widths)

    for c_idx, text in enumerate(headers):
        cell = tbl.rows[0].cells[c_idx]
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        set_cell_margins(cell, top=24, bottom=24, left=28, right=28)
        p = cell.paragraphs[0]
        p.alignment = alignments[c_idx]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.05
        p.paragraph_format.keep_with_next = True
        r = p.add_run(text)
        style_run(r, size_pt=7.3, bold=True)

    for r_idx, row_vals in enumerate(rows, start=1):
        tr_pr = tbl.rows[r_idx]._tr.get_or_add_trPr()
        tr_pr.append(OxmlElement("w:cantSplit"))
        is_last = r_idx == len(rows)
        for c_idx, val in enumerate(row_vals):
            cell = tbl.rows[r_idx].cells[c_idx]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            set_cell_margins(cell, top=18, bottom=18, left=28, right=28)
            p = cell.paragraphs[0]
            p.alignment = alignments[c_idx]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.05
            if not is_last:
                p.paragraph_format.keep_with_next = True
            r = p.add_run(val)
            style_run(r, size_pt=7.2)

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(3)


def add_figure(doc: Document, img_path: Path, width_in: float, caption: str) -> None:
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(4)
    p_img.paragraph_format.space_after = Pt(2)
    p_img.paragraph_format.keep_with_next = True
    run = p_img.add_run()
    run.add_picture(str(img_path), width=Inches(width_in))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_cap.paragraph_format.space_before = Pt(0)
    p_cap.paragraph_format.space_after = Pt(4.5)
    p_cap.paragraph_format.line_spacing = 1.08
    r = p_cap.add_run(caption)
    style_run(r, size_pt=7.8)


def build_docx() -> None:
    render_svg_to_png(SVG_PATH, ARCH_PNG_PATH)

    doc = Document()

    # Configure base page layout (Letter, IEEE-like margins)
    sec1 = doc.sections[0]
    sec1.page_width = Inches(8.5)
    sec1.page_height = Inches(11.0)
    sec1.top_margin = Inches(0.65)
    sec1.bottom_margin = Inches(0.65)
    sec1.left_margin = Inches(0.58)
    sec1.right_margin = Inches(0.58)

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(9)

    # ===== SINGLE-COLUMN TITLE BLOCK =====
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_before = Pt(0)
    p_title.paragraph_format.space_after = Pt(6)
    p_title.paragraph_format.line_spacing = 1.12
    r_title = p_title.add_run(
        "Analysis of State Rollback Attacks on Offline Token\nAuthentication Using HMAC-SHA-256"
    )
    style_run(r_title, size_pt=19.0)

    p_auth = doc.add_paragraph()
    p_auth.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_auth.paragraph_format.space_before = Pt(0)
    p_auth.paragraph_format.space_after = Pt(2)
    style_run(p_auth.add_run("I Kadek Mahesa Permana Putra"), size_pt=10.5)

    p_affil = doc.add_paragraph()
    p_affil.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_affil.paragraph_format.space_before = Pt(0)
    p_affil.paragraph_format.space_after = Pt(2)
    p_affil.paragraph_format.line_spacing = 1.15
    style_run(
        p_affil.add_run(
            "Department of Informatics Engineering, Faculty of Engineering\n"
            "University of Mataram, Mataram, Indonesia"
        ),
        size_pt=9.0,
        italic=True,
    )

    p_meta = doc.add_paragraph()
    p_meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_meta.paragraph_format.space_before = Pt(0)
    p_meta.paragraph_format.space_after = Pt(8)
    style_run(p_meta.add_run("Student ID: F1D02410052 | mahesamp19@gmail.com"), size_pt=8.8)

    # ===== TWO-COLUMN BODY SECTION =====
    sec2 = doc.add_section(WD_SECTION.CONTINUOUS)
    sec2.top_margin = Inches(0.65)
    sec2.bottom_margin = Inches(0.65)
    sec2.left_margin = Inches(0.58)
    sec2.right_margin = Inches(0.58)
    set_section_columns(sec2, 2, space_twips=317)

    # Abstract
    add_body_p(
        doc,
        [
            ("Abstract: ", {"bold": True, "italic": True, "size": 8.5}),
            (
                "Prepaid electricity meters, offline access terminals, and remote IoT controllers "
                "frequently validate digital credit tokens without an active network link. Even when "
                "each token is protected with AES-256-GCM and HMAC-SHA-256, message cryptography alone "
                "cannot stop a device from accepting the same token twice if local storage is rewound to "
                "an earlier backup. In this work, we build a Python laboratory comparing two offline "
                "validators that share identical Encrypt-then-MAC token verification: a Basic validator "
                "backed only by local durable storage, and a Protected validator that chains committed "
                "transitions with SHA-256, binds the chain head to a separate trusted counter, and "
                "recovers from mid-commit power cuts via roll-forward logic. Across ten test scenarios "
                "(T01-T10), both validators block 100% of direct replays, forged tokens, wrong-device "
                "tokens, and wrong-key inputs. Once local storage is restored to a prior snapshot, "
                "however, the Basic validator accepts 20/20 replayed tokens (100% replay acceptance, 0% "
                "detection), while the Protected validator catches 20/20 rollbacks (100% detection, 0% "
                "replay acceptance), catches 20/20 direct local edits, and recovers from 10/10 "
                "mid-commit crashes with zero false positives. Timing tests across 0 B to 4 KB payloads "
                "show that symmetric verification takes just 0.0103 ms in memory, whereas end-to-end "
                "commits take 12.89 ms on Basic (one fsync write) and 25.27 ms on Protected (two fsync "
                "writes), with +146.5% storage overhead per transaction.",
                {"bold": True, "size": 8.5},
            ),
        ],
        indent=False,
        space_after=4.5,
    )

    # Keywords
    add_body_p(
        doc,
        [
            ("Index Terms: ", {"bold": True, "italic": True, "size": 8.5}),
            (
                "offline token authentication, state rollback attack, HMAC-SHA-256, AES-256-GCM, "
                "SHA-256 hash chain, crash recovery.",
                {"bold": True, "size": 8.5},
            ),
        ],
        indent=False,
        space_after=6.5,
    )

    # ===== I. INTRODUCTION =====
    add_h2(doc, "I. Introduction")
    add_body_p(
        doc,
        [
            (
                "Many physical payment and control systems cannot assume constant internet access. "
                "Prepaid electricity meters, remote vending kiosks, and field-deployed IoT locks must "
                "decide locally whether a credit or access token is legitimate. To make that possible, "
                "the issuer and device share secret symmetric keys so the device can verify "
                "authenticity offline before releasing credit or unlocking a relay.",
                {},
            )
        ],
    )
    add_body_p(
        doc,
        [
            (
                "Message authentication by itself does not enforce single use. If a token carries a "
                "valid HMAC-SHA-256 tag today, the exact same bytes will still pass HMAC verification "
                "tomorrow. Offline devices therefore record consumed token identifiers and a monotonic "
                "sequence counter in non-volatile memory to block replays.",
                {},
            )
        ],
    )
    add_body_p(
        doc,
        [
            (
                "The weak spot sits in that local memory. Suppose an attacker dumps the device's local "
                "storage before entering a legitimate token, uses the electricity or credit, and then "
                "flashes the older backup back onto the device. Because the record of the consumed "
                "token disappears, replaying the same token passes cryptographic checks a second time. "
                "This is a ",
                {},
            ),
            ("state rollback attack", {"italic": True}),
            (": the cryptography works as designed, yet validation runs against stale state.", {}),
        ],
    )
    add_body_p(
        doc,
        [
            (
                "To study this failure mode directly, we implemented a reproducible Python prototype "
                "with two side-by-side validators, an interactive prepaid-meter web demo, a CLI runner, "
                "and an automated benchmark suite. Both validators verify tokens identically using "
                "AES-256-GCM and HMAC-SHA-256, isolating state protection as the only variable. The "
                "Basic validator trusts its local state file alone, whereas the Protected validator "
                "chains every commit with SHA-256, anchors the state version and digest head in a "
                "separate trusted counter, and handles crashes between the two writes. Our experiments "
                "quantify both the security gap under rollback and the real runtime and storage costs "
                "of closing it.",
                {},
            )
        ],
    )

    # ===== II. RELATED WORK =====
    add_h2(doc, "II. Related Work")
    add_body_p(
        doc,
        [
            (
                "Recent security work stresses that message authentication and state updates cannot be "
                "treated independently. Safkhani et al. [1] audited ultra-lightweight RFID/IoT mutual "
                "authentication protocols using BAN logic and Scyther, showing that desynchronized "
                "state breaks replay resistance even when message checks appear sound. Similarly, "
                "Byeon [7] examined the IoT Authentication Chains protocol under replay, timestamp "
                "edits, and verifier rollback; adding nonce-bound chaining lifted replay detection from "
                "42% to 100% while moving per-verification latency from 0.18 ms to 0.29 ms.",
                {},
            )
        ],
    )
    add_body_p(
        doc,
        [
            (
                "At the storage layer, rollback remains a known hazard even inside hardware-isolated "
                "enclaves. Fukami et al. [4] analyzed Replay Protected Memory Block (RPMB) "
                "authentication in a closed-source TEE and demonstrated that weak key provisioning lets "
                "an adversary restore stale storage blocks. Keshavarzi et al. [5] formalized crash, "
                "restart, and rollback failure models for TEEs and built TEE-Rex to recover state "
                "reliably when local persistence can be rewound across power cycles. For low-power "
                "embedded nodes facing abrupt power loss, Han et al. [6] designed crash-consistency "
                "metadata for secure non-volatile memory so rollback recovery stays intact without "
                "corrupting partially written state.",
                {},
            )
        ],
    )
    add_body_p(
        doc,
        [
            (
                "For symmetric primitives and local integrity logging, recent studies guide our "
                "concrete algorithm choices. Bellare and Hoang [2] proved that plain AES-GCM lacks "
                "key-committing security and analyzed committing constructions that bind keys and "
                "messages tightly. Feroz Khan et al. [3] evaluated AES-GCM on resource-limited IoT "
                "nodes and reported low computational delay for authenticated payload protection. On "
                "the logging side, Suwarno et al. [8] benchmarked SHA-256 hash-chained audit trails "
                "against plain file logs across 100,000 entries, observing 100% manipulation detection "
                "at a 135.02% storage increase without needing a heavy blockchain. Our work brings "
                "these threads together in a controlled offline-token testbed that isolates pure crypto "
                "latency from disk synchronization cost.",
                {},
            )
        ],
    )

    # ===== III. PROPOSED METHOD =====
    add_h2(doc, "III. Proposed Method")
    add_h3(doc, "A. Threat Model")
    add_body_p(
        doc,
        [
            ("Following the joint message-and-state threat framing in [1] and [5], the issuer and device share two distinct 32-byte keys, ", {}),
            ("K", {"italic": True}),
            ("HMAC", {"sub": True}),
            (" and ", {}),
            ("K", {"italic": True}),
            ("AES", {"sub": True}),
            (
                ", provisioned out of band and checked programmatically to reject short, all-zero, or "
                "identical keys. An attacker can intercept, replay, alter, or forge tokens using wrong "
                "keys or other device IDs, and can copy, restore, or edit the device's local storage "
                "file (",
                {},
            ),
            ("local_state.json", {"font": "Consolas", "size": 8.0}),
            (
                "). The attacker does not know either secret key and cannot break SHA-256, "
                "HMAC-SHA-256, or AES-256-GCM. On the Protected validator, we assume the attacker "
                "cannot silently rewind the separately stored trusted counter, which models an isolated "
                "monotonic hardware counter such as eMMC RPMB or a Secure Element [4]; simulating this "
                "counter as a second file on the same host is treated explicitly as a lab limitation.",
                {},
            ),
        ],
    )
    add_body_p(
        doc,
        [
            (
                "The validator must meet three goals: (G1) accept only genuine, unmodified tokens bound "
                "to its own device ID; (G2) accept each valid token at most once; and (G3) catch any "
                "local storage rollback or direct edit before crediting the device.",
                {},
            )
        ],
    )

    add_h3(doc, "B. Architecture and Rationale for Cryptographic Choices")
    add_body_p(
        doc,
        [
            ("Fig. 1 shows the lab architecture. An offline Token Issuer builds encrypted tokens, while ", {}),
            ("BasicDeviceValidator", {"font": "Consolas", "size": 8.0}),
            (" and ", {}),
            ("ProtectedDeviceValidator", {"font": "Consolas", "size": 8.0}),
            (" verify them locally against durable JSON storage. Every component choice is backed by recent findings:", {}),
        ],
    )
    add_body_p(
        doc,
        [
            ("First, we encrypt the JSON payload ", {}),
            ("{credit, counter, memo}", {"font": "Consolas", "size": 8.0}),
            (
                " with AES-256-GCM (NIST SP 800-38D) using a fresh 96-bit OS CSPRNG nonce and "
                "length-prefixed AAD binding ",
                {},
            ),
            ("device_id", {"font": "Consolas", "size": 8.0}),
            (" and ", {}),
            ("token_id", {"font": "Consolas", "size": 8.0}),
            (
                ", chosen for its low compute cost on constrained devices [3]. Second, we wrap the "
                "header, nonce, and ciphertext in an outer HMAC-SHA-256 tag (NIST FIPS 198-1) under "
                "Encrypt-then-MAC with a separate key ",
                {},
            ),
            ("K", {"italic": True}),
            ("HMAC", {"sub": True}),
            (", verified via ", {}),
            ("hmac.compare_digest", {"font": "Consolas", "size": 8.0}),
            (
                ". As shown by Bellare and Hoang [2], adding a key-separated MAC layer addresses "
                "AES-GCM's lack of key commitment and rejects forged envelopes before decryption ever "
                "executes. Third, to catch direct edits to local balances without blockchain overhead "
                "[8], the Protected validator maintains a SHA-256 hash chain (NIST FIPS 180-4) "
                "initialized at head_0 = SHA-256(\"GENESIS|\" || device_id) and updated on commit i as:",
                {},
            ),
        ],
    )
    add_equation(doc, 'head_i = SHA-256(head_{i-1} || "|" || counter || "|" || token_id || "|" || balance_after)', "1")

    add_figure(
        doc,
        ARCH_PNG_PATH,
        3.45,
        "Fig. 1. Architecture of the offline token authentication lab. Both validators share "
        "Encrypt-then-MAC verification; only Protected adds the SHA-256 hash chain and the separate "
        "trusted counter.",
    )

    add_body_p(
        doc,
        [
            ("Fourth, because a rolled-back file still holds a self-consistent hash chain, the Protected validator stores ", {}),
            ("(version, last_counter, state_head)", {"font": "Consolas", "size": 8.0}),
            (
                " in a separate trusted counter [4], [5]. Fifth, following crash-consistency "
                "requirements for power-interrupted embedded storage [6], every commit writes to a "
                "temporary file, calls ",
                {},
            ),
            ("flush()", {"font": "Consolas", "size": 8.0}),
            (" and ", {}),
            ("os.fsync()", {"font": "Consolas", "size": 8.0}),
            (", and swaps it atomically via ", {}),
            ("os.replace()", {"font": "Consolas", "size": 8.0}),
            (". Protected commits ", {}),
            ("local_state.json", {"font": "Consolas", "size": 8.0}),
            (" first and ", {}),
            ("trusted_counter.json", {"font": "Consolas", "size": 8.0}),
            (" second. If power drops between the two writes, startup detects ", {}),
            ("local.version == tc.version + 1", {"font": "Consolas", "size": 8.0}),
            (" with a valid chain extending ", {}),
            ("tc.state_head", {"font": "Consolas", "size": 8.0}),
            (" and performs ", {}),
            ("roll-forward recovery", {"italic": True}),
            (" to sync the counter without accepting the interrupted token twice. If ", {}),
            ("local.version < tc.version", {"font": "Consolas", "size": 8.0}),
            (" or heads diverge, validation stops with ", {}),
            ("ROLLBACK_DETECTED", {"font": "Consolas", "size": 8.0}),
            ("; direct ledger edits fail chain verification with ", {}),
            ("STATE_TAMPERED", {"font": "Consolas", "size": 8.0}),
            (".", {}),
        ],
        indent=False,
    )

    add_h3(doc, "C. Evaluation Scenarios and Metrics")
    add_body_p(
        doc,
        [
            (
                "Table I lists the ten automated test scenarios (T01-T10). Security scenarios run 20 "
                "independent trials each with fresh ephemeral keys, and mid-commit crash recovery (T10) "
                "runs 10 trials. We also benchmark 100 fresh valid tokens per validator for end-to-end "
                "latency, throughput, false positive rate, memory (",
                {},
            ),
            ("tracemalloc", {"font": "Consolas", "size": 8.0}),
            (
                " peak and RSS), storage growth, and durable write count, plus payload scaling across "
                "0 B, 256 B, 1024 B, and 4096 B memos (50 reps each) and pure in-memory crypto "
                "microbenchmarks (500 reps per size). Security metrics follow standard rates:",
                {},
            ),
        ],
    )
    add_equation(doc, "RAR = (N_accepted_replay / N_replay_attempts) x 100%", "2")
    add_equation(doc, "RDR = (N_detected_rollback / N_rollback_attempts) x 100%", "3")
    add_equation(doc, "FPR = (N_normal_rejected / N_normal_attempts) x 100%", "4")

    add_table_block(
        doc,
        "Table I",
        "Security, Integrity, and Resilience Test Scenarios",
        ["ID", "Scenario", "Expected Behavior"],
        [
            ["T01", "Valid token, first use", "Both accept"],
            ["T02", "Direct replay (no rollback)", "Both reject (REPLAY_DETECTED)"],
            ["T03", "Token tampered (ct/HMAC/nonce/tag)", "Both reject (HMAC_INVALID)"],
            ["T04", "Token for another device", "Both reject (WRONG_DEVICE)"],
            ["T05", "Wrong HMAC or AES key", "Both reject (HMAC/GCM fail)"],
            ["T06", "Replay after state rollback", "Basic: accept; Protected: reject"],
            ["T07", "Rollback detection", "Basic: 0%; Protected: 100%"],
            ["T08", "Direct local state tampering", "Basic: missed; Protected: STATE_TAMPERED"],
            ["T09", "Clean restart + new token", "Both recover and accept"],
            ["T10", "Mid-commit crash (Protected)", "Roll-forward; reject replay; accept next"],
        ],
        [0.34, 1.48, 1.64],
        [WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT],
    )

    # ===== IV. RESULTS AND DISCUSSION =====
    add_h2(doc, "IV. Results and Discussion")
    add_h3(doc, "A. Security and Resilience Outcomes")
    add_body_p(
        doc,
        [
            ("All 29 unit, standard-vector (FIPS 180-4, RFC 4231, NIST SP 800-38D), security, and API tests in ", {}),
            ("pytest", {"font": "Consolas", "size": 8.0}),
            (" pass on Windows 11 (AMD64, 12 logical cores, Python 3.14.7, ", {}),
            ("cryptography 51.0.1", {"font": "Consolas", "size": 8.0}),
            ("). Table II reports the scenario trial results.", {}),
        ],
    )

    add_table_block(
        doc,
        "Table II",
        "Measured Scenario Outcomes (20 Trials; T10: 10 Trials)",
        ["Scenario", "Basic", "Protected"],
        [
            ["T01 Valid first use", "20/20 accepted", "20/20 accepted"],
            ["T02 Direct replay", "0/20 accepted", "0/20 accepted"],
            ["T03 Tampered token", "0/20 accepted", "0/20 accepted"],
            ["T04 Wrong-device token", "0/20 accepted", "0/20 accepted"],
            ["T05 Wrong HMAC/AES key", "0/20 accepted", "0/20 accepted"],
            ["T06 Replay after rollback", "20/20 (RAR 100%)", "0/20 (RAR 0%)"],
            ["T07 Rollback detected", "0/20 (RDR 0%)", "20/20 (RDR 100%)"],
            ["T08 Local state tampering", "0/20 detected", "20/20 detected"],
            ["T09 Clean restart", "20/20 ok", "20/20 ok"],
            ["T10 Mid-commit crash", "N/A", "10/10 recovered"],
        ],
        [1.46, 1.00, 1.00],
        [WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER],
    )

    add_body_p(
        doc,
        [
            (
                "When storage is untouched, Basic and Protected match completely: all valid first-use "
                "tokens pass (T01), while every direct replay (T02), tampered envelope (T03), "
                "wrong-device token (T04), and wrong-key token (T05) is rejected. Once a "
                "pre-redemption snapshot is restored, the gap becomes stark. Basic accepts 20/20 "
                "replayed tokens (RAR 100%, RDR 0%), confirming the offline rollback risk analyzed in "
                "[1] and [5]. Protected catches 20/20 rollbacks (RDR 100%) and blocks every replay "
                "(RAR 0%), aligning with the 100% replay-detection improvement reported by Byeon [7] "
                "after hardening IoT chains. For direct edits to ",
                {},
            ),
            ("local_state.json", {"font": "Consolas", "size": 8.0}),
            (" (T08), Basic misses 20/20 modifications while Protected flags 20/20 as ", {}),
            ("STATE_TAMPERED", {"font": "Consolas", "size": 8.0}),
            (
                ", matching the 100% hash-chain tamper detection observed by Suwarno et al. [8]. Both "
                "validators survive 20/20 clean restarts (T09), and Protected recovers cleanly from "
                "10/10 simulated mid-commit power cuts (T10) via roll-forward without double-accepting "
                "the interrupted token, consistent with crash-consistency goals in [6].",
                {},
            ),
        ],
    )
    add_body_p(
        doc,
        [
            (
                "In our guided rollback demo (Token #1 for +100 credit, snapshot at v1, Token #2 for "
                "+125 credit, rollback to v1, replay of Token #2), HMAC verification passes on both "
                "devices. Basic dispenses 350 total credit from 225 worth of purchased tokens, whereas "
                "Protected halts with ",
                {},
            ),
            ("ROLLBACK_DETECTED", {"font": "Consolas", "size": 8.0}),
            (" and holds dispensed credit at 225.", {}),
        ],
    )

    add_h3(doc, "B. Performance, Scaling, and Overhead")
    add_body_p(
        doc,
        [
            (
                "Tables III and IV summarize the 100-transaction durability run and pure in-memory "
                "cryptography tests, and Fig. 2 plots end-to-end validation latency from 0 B to 4096 B.",
                {},
            )
        ],
    )

    add_table_block(
        doc,
        "Table III",
        "End-to-End Durability & Overhead Metrics (100 Tx / Device)",
        ["Metric", "Basic", "Protected"],
        [
            ["Mean validation latency", "12.89 ms", "25.27 ms"],
            ["Median / p95 latency", "12.70 / 16.77 ms", "24.77 / 30.77 ms"],
            ["Throughput", "77.3 tx/s", "39.5 tx/s"],
            ["False positive rate (FPR)", "0.0% (0/100)", "0.0% (0/100)"],
            ["tracemalloc peak memory", "0.185 MB", "0.227 MB"],
            ["Storage after 100 tx", "10,992 B", "27,094 B"],
            ["Storage per transaction", "109.92 B", "270.94 B"],
            ["Durable writes per tx", "1.0", "2.0"],
        ],
        [1.52, 0.97, 0.97],
        [WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT, WD_ALIGN_PARAGRAPH.RIGHT],
    )

    add_table_block(
        doc,
        "Table IV",
        "In-Memory Crypto Microbenchmark (500 Reps / Size)",
        ["Memo Size", "Envelope", "Issue Mean", "Verify+Dec", "Throughput"],
        [
            ["0 B", "86 B", "0.0121 ms", "0.0103 ms", "96,697 ops/s"],
            ["256 B", "352 B", "0.0122 ms", "0.0104 ms", "95,973 ops/s"],
            ["1024 B", "1120 B", "0.0172 ms", "0.0139 ms", "71,989 ops/s"],
            ["4096 B", "4192 B", "0.0225 ms", "0.0176 ms", "56,736 ops/s"],
        ],
        [0.54, 0.56, 0.72, 0.72, 0.92],
        [
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ],
    )

    add_figure(
        doc,
        LATENCY_PNG_PATH,
        3.40,
        "Fig. 2. Mean end-to-end validation latency across payload sizes (50 repetitions each). "
        "Latency stays flat from 0 B to 4 KB while doubling from 1 to 2 durable writes.",
    )

    add_h3(doc, "C. Discussion and Limitations")
    add_body_p(
        doc,
        [
            ("Comparing Tables III and IV with Fig. 2 shows that ", {}),
            ("synchronous disk persistence, not cryptography", {"italic": True}),
            (
                ", drives total validation time. Pure HMAC-SHA-256 verification and AES-256-GCM "
                "decryption take only 0.0103 ms at 0 B (under 0.1% of end-to-end latency), agreeing "
                "with the low symmetric-crypto overhead reported in [3] and [7]. End-to-end latency "
                "stays nearly flat across 0 B to 4 KB (~12 ms on Basic vs ~25 ms on Protected) and "
                "scales almost 2x because Protected executes two atomic ",
                {},
            ),
            ("os.fsync()", {"font": "Consolas", "size": 8.0}),
            (
                " commits instead of one, echoing the non-volatile synchronization bottleneck studied "
                "by Han et al. [6]. Memory remains small (0.227 MB peak Python allocation; ~42.8 MB "
                "RSS). On storage, Protected adds +161.02 B/tx (+146.5%, ratio 1:2.46 vs Basic's "
                "109.92 B/tx). This tracks closely with the +135.02% linear storage overhead (ratio "
                "1:2.35) reported for hash-chained logs by Suwarno et al. [8]; our extra ~11.5% comes "
                "from storing both ",
                {},
            ),
            ("prev_head", {"font": "Consolas", "size": 8.0}),
            (" and ", {}),
            ("state_head", {"font": "Consolas", "size": 8.0}),
            (" per JSON entry plus the 164 B trusted counter record.", {}),
        ],
    )
    add_body_p(
        doc,
        [
            (
                "These numbers also explain why both state layers are needed in real hardware. A "
                "SHA-256 hash chain catches direct edits to ",
                {},
            ),
            ("local_state.json", {"font": "Consolas", "size": 8.0}),
            (
                ", yet rolling back the whole file still leaves a valid chain from genesis. Conversely, "
                "hardware monotonic counters such as eMMC RPMB [4], Secure Elements, or TEE counters "
                "[5] have tiny storage budgets and cannot hold full ledgers. Compressing unbounded "
                "history into one 32-byte ",
                {},
            ),
            ("state_head", {"font": "Consolas", "size": 8.0}),
            (
                " bound to a monotonic hardware counter lifts the physical attack bar from cheap flash "
                "cloning to invasive silicon-level tampering whose cost exceeds prepaid utility credit.",
                {},
            ),
        ],
    )
    add_body_p(
        doc,
        [
            ("Two limits remain in this prototype. First, ", {}),
            ("trusted_counter.json", {"font": "Consolas", "size": 8.0}),
            (
                " is simulated as a second file on the same Windows host; an attacker with host root "
                "access could rewind both files, so production meters must place the counter in "
                "hardware monotonic storage [4], [5]. Second, storing every hash-chained entry grows "
                "linearly (~271 B/tx) and requires periodic checkpointing or pruning on long-lived "
                "devices [8].",
                {},
            ),
        ],
    )

    # ===== V. CONCLUSION =====
    add_h2(doc, "V. Conclusion")
    add_body_p(
        doc,
        [
            (
                "We built and tested two offline token validators combining AES-256-GCM, HMAC-SHA-256, "
                "and SHA-256 hash chaining anchored to a separate trusted counter. Without rollback, "
                "both reject 100% of direct replays, tampered envelopes, wrong-device tokens, and "
                "wrong-key inputs. Under local snapshot rollback, Basic accepts 100% of replays while "
                "Protected detects 100% of rollbacks and direct local edits, rejects all replays, and "
                "recovers from 10/10 mid-commit crashes with a 0% false positive rate. Benchmarks prove "
                "that pure cryptography costs ~0.010 ms, whereas rollback resistance costs one extra "
                "durable ",
                {},
            ),
            ("fsync", {"font": "Consolas", "size": 8.0}),
            (
                " write (+12.38 ms on Windows 11 NTFS) and +161.02 B/tx (+146.5%) of ledger storage. "
                "Future work will bind the counter to hardware RPMB/TPM storage, add signed checkpoint "
                "pruning, and port the validator to an embedded microcontroller.",
                {},
            ),
        ],
    )
    add_body_p(
        doc,
        [
            ("Artifact Availability: ", {"bold": True, "size": 8.2}),
            (
                "Source code, interactive Web/CLI demo, 29 automated tests, and raw benchmark outputs "
                "are available at ",
                {"size": 8.2},
            ),
            ("https://github.com/Vuxyn/offline-token-lab", {"font": "Consolas", "size": 7.8}),
            (" (release tag ", {"size": 8.2}),
            ("v1.0.0", {"font": "Consolas", "size": 7.8}),
            (").", {"size": 8.2}),
        ],
        indent=False,
        space_after=5,
    )

    # ===== REFERENCES =====
    add_h2(doc, "References")
    refs = [
        (
            "[1] ",
            'M. Safkhani, S. Rostampour, Y. Bendavid, S. Sadeghi, and N. Bagheri, "Improving RFID/IoT-based generalized ultra-lightweight mutual authentication protocols," ',
            "Journal of Information Security and Applications",
            ", vol. 67, p. 103194, 2022, doi: 10.1016/j.jisa.2022.103194.",
        ),
        (
            "[2] ",
            'M. Bellare and V. T. Hoang, "Efficient schemes for committing authenticated encryption," in ',
            "Advances in Cryptology - EUROCRYPT 2022",
            ", LNCS, vol. 13276, pp. 845-875, 2022, doi: 10.1007/978-3-031-07085-3_29.",
        ),
        (
            "[3] ",
            'A. B. Feroz Khan, S. Kalpana Devi, and K. Rama Devi, "An enhanced AES-GCM based security protocol for securing the IoT communication," ',
            "Scientific and Technical Journal of Information Technologies, Mechanics and Optics",
            ", vol. 23, no. 4, pp. 711-719, 2023, doi: 10.17586/2226-1494-2023-23-4-711-719.",
        ),
        (
            "[4] ",
            'A. Fukami, R. Buurke, and Z. Geradts, "Exploiting RPMB authentication in a closed source TEE implementation," ',
            "Forensic Science International: Digital Investigation",
            ", vol. 48, p. 301682, 2024, doi: 10.1016/j.fsidi.2023.301682.",
        ),
        (
            "[5] ",
            'S. Keshavarzi, G. Chockler, and A. Gotsman, "TEE is not a healer: Rollback-resistant reliable storage," in ',
            "Proc. 39th Int. Symp. Distributed Computing (DISC 2025)",
            ", LIPIcs, vol. 356, pp. 39:1-39:18, 2025, doi: 10.4230/LIPIcs.DISC.2025.39.",
        ),
        (
            "[6] ",
            'Y. Han, Z. Hu, J. Choi, K. A. Zubair, A. Awad, C. Jung, and B. B. Kang, "A novel efficient crash consistency solution enabling rollback recovery for secure NVM in low-power energy harvesting systems," ',
            "IEEE Transactions on Dependable and Secure Computing",
            ", vol. 22, no. 3, pp. 2179-2196, 2025, doi: 10.1109/TDSC.2024.3479284.",
        ),
        (
            "[7] ",
            'H. Byeon, "A security analysis and lightweight hardening of the Authentication Chains protocol for the Internet of Things," ',
            "International Journal of Safety and Security Engineering",
            ", vol. 16, no. 1, pp. 169-176, 2026, doi: 10.18280/ijsse.160114.",
        ),
        (
            "[8] ",
            'S. Suwarno, M. Siahaan, and V. Lim, "A comparative analysis of the effectiveness of hash-chain-based and traditional logging audit trail systems in detecting data manipulation," ',
            "JOIV: International Journal on Informatics Visualization",
            ", vol. 10, no. 4, pp. 1417-1424, 2026, doi: 10.62527/joiv.10.4.4749.",
        ),
    ]

    for num, pre, venue, post in refs:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        pf = p.paragraph_format
        pf.left_indent = Inches(0.22)
        pf.first_line_indent = Inches(-0.22)
        pf.space_before = Pt(0)
        pf.space_after = Pt(2.4)
        pf.line_spacing = 1.08
        pf.keep_together = True
        style_run(p.add_run(num + pre), size_pt=7.7)
        style_run(p.add_run(venue), size_pt=7.7, italic=True)
        style_run(p.add_run(post), size_pt=7.7)

    doc.save(str(OUT_DOCX))
    print(f"Generated {OUT_DOCX} ({OUT_DOCX.stat().st_size} bytes)")


if __name__ == "__main__":
    build_docx()
