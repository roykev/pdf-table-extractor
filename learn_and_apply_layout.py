#!/usr/bin/env python3
"""
Learn page layout from an annotated PDF (with red digit pairs 1..6) and apply it to a target PDF.

Labels:
  1: sub-category (text)
  2: category (text)
  3: image (crop)
  4: table (extract)
  5: diagrams (crop)
  6: colors (crop)

Output: Side-by-side HTML showing original page and extracted elements per page.
"""

import os
import io
import json
import math
import logging
from dataclasses import dataclass
from typing import Dict, List, Tuple, Optional

import fitz  # PyMuPDF
import numpy as np
from PIL import Image

from pathlib import Path

import subprocess

import tabula

# Local modules
from pdf_table_extractor import PDFTableExtractor

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


@dataclass
class LayoutTemplate:
    # label -> [top, left, bottom, right] in relative coords (0..1) of the annotated page
    relative_boxes: Dict[str, List[float]]

    def to_json(self) -> str:
        return json.dumps({k: v for k, v in self.relative_boxes.items()}, indent=2)

    @staticmethod
    def from_json_str(s: str) -> "LayoutTemplate":
        data = json.loads(s)
        return LayoutTemplate(relative_boxes=data)


def _render_page_to_image(page: fitz.Page, scale: float = 2.0) -> Image.Image:
    mat = fitz.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=mat)
    return Image.open(io.BytesIO(pix.tobytes('png'))).convert('RGB')


def _detect_red_digit_pairs(annot_pdf_path: str) -> Dict[str, List[Tuple[float, float]]]:
    """Detect red digit markers 1..6 and return centers per digit in PDF coords of the annotated page."""
    doc = fitz.open(annot_pdf_path)
    page = doc[0]
    img = _render_page_to_image(page, scale=3.0)
    w, h = img.size
    scale_x = w / page.rect.width
    scale_y = h / page.rect.height

    arr = np.array(img)
    R, G, B = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    mask = (R > 180) & (G < 120) & (B < 120) & ((R - ((G + B) // 2)) > 60)

    H, W = mask.shape
    visited = np.zeros((H, W), dtype=bool)
    from collections import deque

    components: List[Tuple[int, int, int, int]] = []
    for y in range(H):
        xs = np.where(mask[y])[0]
        for x in xs:
            if visited[y, x]:
                continue
            q = deque([(y, x)])
            visited[y, x] = True
            ys: List[int] = []
            xs2: List[int] = []
            cnt = 0
            while q:
                cy, cx = q.popleft()
                ys.append(cy)
                xs2.append(cx)
                cnt += 1
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < H and 0 <= nx < W and not visited[ny, nx] and mask[ny, nx]:
                        visited[ny, nx] = True
                        q.append((ny, nx))
            if 30 <= cnt <= 50000:
                y0, y1 = min(ys), max(ys)
                x0, x1 = min(xs2), max(xs2)
                components.append((x0, y0, x1, y1))

    # OCR each component for a single digit 1..6 using tesseract
    labels: Dict[str, List[Tuple[float, float]]] = {str(i): [] for i in range(1, 7)}
    import tempfile
    for (x0, y0, x1, y1) in components:
        pad = 4
        cx0 = max(0, x0 - pad)
        cy0 = max(0, y0 - pad)
        cx1 = min(W - 1, x1 + pad)
        cy1 = min(H - 1, y1 + pad)
        crop = Image.fromarray(arr[cy0:cy1 + 1, cx0:cx1 + 1])
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
            crop.save(f.name)
            out = f.name[:-4]
        try:
            cmd = [
                'tesseract', f.name, out,
                '--psm', '10', '-l', 'eng',
                '-c', 'tessedit_char_whitelist=123456'
            ]
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            with open(out + '.txt', 'r') as tf:
                txt = tf.read().strip()
            if txt in labels:
                cx = (cx0 + cx1) / 2.0
                cy = (cy0 + cy1) / 2.0
                pdf_x = cx / scale_x
                pdf_y = cy / scale_y
                labels[txt].append((pdf_x, pdf_y))
        except Exception:
            pass
        finally:
            try:
                os.remove(f.name)
                if os.path.exists(out + '.txt'):
                    os.remove(out + '.txt')
            except Exception:
                pass

    doc.close()
    return labels


def learn_template_from_annotations(annot_pdf_path: str) -> LayoutTemplate:
    labels = _detect_red_digit_pairs(annot_pdf_path)
    logger.info(f"Detected labels: {labels}")
    
    doc = fitz.open(annot_pdf_path)
    page = doc[0]
    w, h = page.rect.width, page.rect.height

    relative_boxes: Dict[str, List[float]] = {}
    for d in map(str, range(1, 7)):
        pts = labels.get(d, [])
        if len(pts) != 2:
            logger.warning(f"Label {d}: expected 2 markers, found {len(pts)} - skipping")
            continue
        
        # We have exactly 2 points - pair them as TL and BR
        (x1, y1), (x2, y2) = pts[0], pts[1]
        
        # Determine which is top-left and which is bottom-right
        # Assuming first point is TL, second is BR (or vice versa)
        x0, x1 = min(x1, x2), max(x1, x2)
        y0, y1 = min(y1, y2), max(y1, y2)
        
        # Convert to relative [top,left,bottom,right]
        rel = [y0 / h, x0 / w, y1 / h, x1 / w]
        relative_boxes[d] = rel
        logger.info(f"Learned label {d} box (rel): {rel}")

    doc.close()
    return LayoutTemplate(relative_boxes=relative_boxes)


def ensure_ocr_pdf(src_pdf: str, ocr_pdf: str) -> str:
    if os.path.exists(ocr_pdf):
        return ocr_pdf
    logger.info("Creating OCR PDF ...")
    import tempfile
    doc = fitz.open(src_pdf)
    with tempfile.TemporaryDirectory() as tmp:
        out_doc = fitz.open()
        for i in range(len(doc)):
            page = doc[i]
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
            img_path = os.path.join(tmp, f'p_{i+1}.png')
            pix.save(img_path)
            # tesseract to searchable pdf
            base = os.path.join(tmp, f'p_{i+1}_ocr')
            try:
                subprocess.run(['tesseract', img_path, base, '-l', 'eng', 'pdf'], check=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                pd = fitz.open(base + '.pdf')
                out_doc.insert_pdf(pd)
                pd.close()
            except Exception as e:
                logger.warning(f"OCR failed on page {i+1}: {e}")
        out_doc.save(ocr_pdf)
        out_doc.close()
    doc.close()
    return ocr_pdf


def extract_table_from_area(pdf_path: str, page_index_1based: int, area_abs: List[float]):
    """Run Tabula on a single area and return the best DataFrame or None."""
    best_df = None
    best_score = -1
    for lattice, stream, guess in (
        (True, False, False),
        (True, False, True),
        (False, True, True),
        (False, True, False),
    ):
        try:
            dfs = tabula.read_pdf(
                pdf_path,
                pages=page_index_1based,
                area=area_abs,
                guess=guess,
                lattice=lattice,
                stream=stream,
                multiple_tables=True,
                pandas_options={'header': None}
            ) or []
        except Exception:
            dfs = []
        for df in dfs:
            if df is None:
                continue
            df = df.dropna(how='all').dropna(axis=1, how='all')
            if df.empty:
                continue
            score = df.shape[0] * df.shape[1]
            if score > best_score:
                best_score = score
                best_df = df
    return best_df


def ocr_text_from_area(page_image: Image.Image, area_pixels: Tuple[int, int, int, int]) -> str:
    x0, y0, x1, y1 = area_pixels
    crop = page_image.crop((x0, y0, x1, y1))
    import tempfile
    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
        crop.save(f.name)
        out = f.name[:-4]
    try:
        subprocess.run(['tesseract', f.name, out, '-l', 'eng'], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        with open(out + '.txt', 'r') as tf:
            return tf.read().strip()
    except Exception as e:
        logger.warning(f"tesseract OCR failed: {e}")
        return ""
    finally:
        try:
            os.remove(f.name)
            if os.path.exists(out + '.txt'):
                os.remove(out + '.txt')
        except Exception:
            pass


def build_side_by_side_html(
    src_pdf: str,
    outputs_per_page: Dict[int, Dict[str, Dict]],
    output_html: str
):
    doc = fitz.open(src_pdf)
    html = [
        '<!DOCTYPE html><html><head><meta charset="utf-8">',
        '<title>Layout Extraction</title>',
        '<style>body{font-family:Arial;margin:20px;background:#f5f5f5} .container{max-width:1400px;margin:0 auto;background:#fff;padding:20px;border-radius:8px;box-shadow:0 2px 10px rgba(0,0,0,0.1)} .row{display:flex;gap:20px;margin-bottom:30px} .col{flex:1} img{max-width:100%;height:auto;border:1px solid #ccc} h2{margin:0 0 10px} .card{background:#fafafa;border:1px solid #ddd;padding:10px;border-radius:6px;margin-bottom:10px}</style>',
        '</head><body><div class="container">',
        '<h1>Learned Layout Extraction</h1>'
    ]

    for i in range(len(doc)):
        page_num = i + 1
        page = doc[i]
        # original page image
        img = _render_page_to_image(page, scale=1.5)
        import base64
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        b64 = base64.b64encode(buf.getvalue()).decode('utf-8')

        html.append(f'<div class="row"><div class="col"><h2>Page {page_num} - Original</h2>')
        html.append(f'<img src="data:image/png;base64,{b64}">')
        html.append('</div><div class="col">')
        html.append('<h2>Extracted</h2>')

        out = outputs_per_page.get(page_num, {})
        # 1 Sub-category
        if '1' in out and out['1'].get('text'):
            html.append('<div class="card"><b>Sub-category (1)</b><br>')
            html.append(f"<pre>{out['1']['text']}</pre></div>")
        # 2 Category
        if '2' in out and out['2'].get('text'):
            html.append('<div class="card"><b>Category (2)</b><br>')
            html.append(f"<pre>{out['2']['text']}</pre></div>")
        # 3 Image
        if '3' in out and out['3'].get('image_b64'):
            html.append('<div class="card"><b>Image (3)</b><br>')
            html.append(f"<img src='data:image/png;base64,{out['3']['image_b64']}'>")
            html.append('</div>')
        # 4 Table
        if '4' in out and out['4'].get('table_html'):
            html.append('<div class="card"><b>Table (4)</b><br>')
            html.append(out['4']['table_html'])
            html.append('</div>')
        # 5 Diagrams
        if '5' in out and out['5'].get('image_b64'):
            html.append('<div class="card"><b>Diagrams (5)</b><br>')
            html.append(f"<img src='data:image/png;base64,{out['5']['image_b64']}'>")
            html.append('</div>')
        # 6 Colors
        if '6' in out and out['6'].get('image_b64'):
            html.append('<div class="card"><b>Colors (6)</b><br>')
            html.append(f"<img src='data:image/png;base64,{out['6']['image_b64']}'>")
            html.append('</div>')

        html.append('</div></div>')

    html.append('</div></body></html>')
    Path(output_html).parent.mkdir(parents=True, exist_ok=True)
    with open(output_html, 'w', encoding='utf-8') as f:
        f.write('\n'.join(html))
    logger.info(f"HTML generated: {output_html}")


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Learn layout from annotated PDF and apply to target PDF')
    parser.add_argument('--annot', required=True, help='Annotated single-page PDF with red digit markers')
    parser.add_argument('--target', required=True, help='Target PDF to apply layout to')
    parser.add_argument('--output-html', required=True, help='Output HTML path')
    parser.add_argument('--use-ocr', action='store_true', help='Use OCR PDF for table extraction')
    args = parser.parse_args()

    template = learn_template_from_annotations(args.annot)
    if not template.relative_boxes:
        logger.error('No layout boxes learned; aborting')
        return

    target_doc = fitz.open(args.target)
    # Prepare OCR PDF if requested
    ocr_pdf_path = None
    if args.use_ocr:
        ocr_pdf_path = os.path.join(str(Path(args.target).parent), Path(args.target).stem + '_ocr.pdf')
        ocr_pdf_path = ensure_ocr_pdf(args.target, ocr_pdf_path)

    outputs_per_page: Dict[int, Dict[str, Dict]] = {}

    for i in range(len(target_doc)):
        page_num = i + 1
        page = target_doc[i]
        logger.info(f'Processing target page {page_num} ...')
        # Page image for OCR/text and crops
        page_img = _render_page_to_image(page, scale=2.0)
        pw, ph = page.rect.width, page.rect.height
        img_w, img_h = page_img.size
        sx, sy = img_w / pw, img_h / ph

        page_outputs: Dict[str, Dict] = {}

        # Helper to get absolute PDF coords and pixel coords from relative box
        def rel_to_abs(rel_box: List[float]):
            top, left, bottom, right = rel_box
            y0 = top * ph
            x0 = left * pw
            y1 = bottom * ph
            x1 = right * pw
            # pixel coords
            px0, py0 = int(x0 * sx), int(y0 * sy)
            px1, py1 = int(x1 * sx), int(y1 * sy)
            return (x0, y0, x1, y1), (px0, py0, px1, py1)

        # 1,2 text
        for lbl in ('1', '2'):
            if lbl in template.relative_boxes:
                _, pix_box = rel_to_abs(template.relative_boxes[lbl])
                text = ocr_text_from_area(page_img, pix_box)
                page_outputs[lbl] = {'text': text}

        # 3,5,6 images
        import base64
        for lbl in ('3', '5', '6'):
            if lbl in template.relative_boxes:
                _, (x0, y0, x1, y1) = rel_to_abs(template.relative_boxes[lbl])
                crop = page_img.crop((x0, y0, x1, y1))
                buf = io.BytesIO()
                crop.save(buf, format='PNG')
                page_outputs[lbl] = {'image_b64': base64.b64encode(buf.getvalue()).decode('utf-8')}

        # 4 table
        if '4' in template.relative_boxes:
            (x0, y0, x1, y1), _ = rel_to_abs(template.relative_boxes['4'])
            # Tabula expects [top,left,bottom,right] in points, top-left origin (same as PyMuPDF)
            area_abs = [y0, x0, y1, x1]
            table_pdf = ocr_pdf_path if ocr_pdf_path else args.target
            df = extract_table_from_area(table_pdf, page_num, area_abs)
            if df is not None:
                # Make HTML table
                html_table = '<table border="1" cellspacing="0" cellpadding="4"><thead><tr>'
                cols = [str(c) if c is not None else '' for c in df.columns]
                html_table += ''.join(f'<th>{c}</th>' for c in cols)
                html_table += '</tr></thead><tbody>'
                for _, row in df.iterrows():
                    html_table += '<tr>' + ''.join(f'<td>{"" if v is None else v}</td>' for v in row) + '</tr>'
                html_table += '</tbody></table>'
                page_outputs['4'] = {'table_html': html_table}

        outputs_per_page[page_num] = page_outputs

    build_side_by_side_html(args.target, outputs_per_page, args.output_html)


if __name__ == '__main__':
    main()


