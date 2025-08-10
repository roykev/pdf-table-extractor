"""
Final PDF Table Extraction System
Uses learned layout from example document and applies it flexibly to target document.
"""

import sys
import os
import io
import base64
import argparse
import time
from typing import List, Dict, Optional

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from kimi_a3b_simple import SimpleKimiA3BExtractor
from run_full_extraction import source_key

import fitz  # PyMuPDF
from PIL import Image

class FinalTableExtractor:
    """Final table extractor using learned layout from example document"""
    
    def __init__(self, target_document: str, example_document: str, output_directory: str):
        self.target_document = target_document
        self.example_document = example_document
        self.output_directory = output_directory
        self.api_key = source_key()
        self.kimi = SimpleKimiA3BExtractor(api_key=self.api_key)
        self.kimi.max_tokens = 4096
        
        # Learned table area (will be set by learn_layout)
        self.table_area = None
        self.margin_factor = 0.1
        
        # Ensure output directory exists
        os.makedirs(self.output_directory, exist_ok=True)
    
    def learn_layout_from_example(self) -> bool:
        """Learn the table area from the annotated example document"""
        try:
            from learn_and_apply_layout import learn_template_from_annotations
            
            print(f"Learning layout from: {self.example_document}")
            template = learn_template_from_annotations(self.example_document)
            
            if template and '4' in template.relative_boxes:  # Section 4 is table
                self.table_area = template.relative_boxes['4']
                print(f"Learned table area: {[round(x, 3) for x in self.table_area]}")
                return True
            else:
                print("No table area found in template, using fallback")
                # Fallback to known working area for Pedrali documents
                self.table_area = [0.37902523933855525, 0.030201342281879196, 0.561792863359443, 0.970357941834452]
                return True
                
        except Exception as e:
            print(f"Error learning layout: {e}")
            print("Using fallback table area")
            # Fallback to known working area
            self.table_area = [0.37902523933855525, 0.030201342281879196, 0.561792863359443, 0.970357941834452]
            return True
    
    def extract_tables_with_retry(self) -> List[Dict]:
        """Extract tables with retry logic for consistency"""
        if not self.table_area:
            if not self.learn_layout_from_example():
                print("Failed to learn layout. Exiting.")
                return []
        
        results = []
        
        with fitz.open(self.target_document) as doc:
            for page_idx in range(len(doc)):
                page_num = page_idx + 1
                page = doc[page_idx]
                pw, ph = page.rect.width, page.rect.height
                
                print(f"Processing page {page_num}...")
                
                # Calculate table area with margins
                area = self._calculate_table_area(pw, ph)
                
                # Render page at high resolution
                mat = fitz.Matrix(2, 2)
                pix = page.get_pixmap(matrix=mat)
                full_img = Image.open(io.BytesIO(pix.tobytes('png')))
                
                # Calculate crop coordinates
                img_w, img_h = full_img.size
                scale_x = img_w / pw
                scale_y = img_h / ph
                
                top, left, bottom, right = area
                crop_x0 = int(left * scale_x)
                crop_y0 = int(top * scale_y)
                crop_x1 = int(right * scale_x)
                crop_y1 = int(bottom * scale_y)
                
                # Ensure crop coordinates are within image bounds
                crop_x0 = max(0, crop_x0)
                crop_y0 = max(0, crop_y0)
                crop_x1 = min(img_w, crop_x1)
                crop_y1 = min(img_h, crop_y1)
                
                print(f"  Crop area: ({crop_x0}, {crop_y0}) to ({crop_x1}, {crop_y1})")
                
                # Crop table region
                table_img = full_img.crop((crop_x0, crop_y0, crop_x1, crop_y1))
                
                # Convert to base64 for HTML
                buf = io.BytesIO()
                table_img.save(buf, format='PNG')
                img_b64 = base64.b64encode(buf.getvalue()).decode('utf-8')
                
                # Extract table with retry logic
                result = self._extract_table_with_retry(table_img, page_num, img_b64)
                if result:
                    results.append(result)
        
        return results
    
    def _extract_table_with_retry(self, table_img, page_num: int, img_b64: str, max_retries: int = 3) -> Optional[Dict]:
        """Extract table with retry logic"""
        for attempt in range(max_retries):
            try:
                print(f"  Attempt {attempt + 1}/{max_retries}...")
                
                # Extract table with Kimi
                page_tables = self.kimi._extract_tables_from_image(table_img, page_num)
                
                if page_tables:
                    df = page_tables[0]['dataframe']
                    result = {
                        'page': page_num,
                        'image_b64': img_b64,
                        'table': {
                            'rows': len(df),
                            'columns': len(df.columns),
                            'headers': list(df.columns) if len(df.columns) > 0 else [],
                            'data': df.values.tolist() if len(df) > 0 else []
                        }
                    }
                    print(f"  Extracted {len(df)}×{len(df.columns)} table")
                    return result
                else:
                    print(f"  No table found in attempt {attempt + 1}")
                    
            except Exception as e:
                print(f"  Error in attempt {attempt + 1}: {e}")
            
            # Wait before retry
            if attempt < max_retries - 1:
                time.sleep(2)
        
        print(f"  Failed to extract table after {max_retries} attempts")
        return None
    
    def _calculate_table_area(self, page_width: float, page_height: float) -> List[float]:
        """Calculate table area with margins"""
        area_with_margins = [
            max(0, self.table_area[0] - self.margin_factor),
            max(0, self.table_area[1] - self.margin_factor),
            min(1, self.table_area[2] + self.margin_factor),
            min(1, self.table_area[3] + self.margin_factor)
        ]
        
        return [
            area_with_margins[0] * page_height,
            area_with_margins[1] * page_width,
            area_with_margins[2] * page_height,
            area_with_margins[3] * page_width
        ]
    
    def generate_html_report(self, results: List[Dict], filename: str = None):
        """Generate HTML report"""
        if not filename:
            base_name = os.path.splitext(os.path.basename(self.target_document))[0]
            filename = os.path.join(self.output_directory, f"{base_name}_final_tables_analysis.html")
        
        html_content = self._generate_html_content(results)
        
        with open(filename, 'w', encoding='utf-8') as f:
            f.write(html_content)
        
        print(f"HTML report generated: {filename}")
        return filename
    
    def _generate_html_content(self, results: List[Dict]) -> str:
        """Generate HTML content"""
        html_parts = [
            '<!DOCTYPE html>',
            '<html lang="en">',
            '<head>',
            '    <meta charset="UTF-8">',
            '    <meta name="viewport" content="width=device-width, initial-scale=1.0">',
            '    <title>PDF Table Extraction Comparison</title>',
            '    <style>',
            '        body {',
            '            font-family: Arial, sans-serif;',
            '            margin: 20px;',
            '            background-color: #f5f5f5;',
            '        }',
            '        .container {',
            '            max-width: 1400px;',
            '            margin: 0 auto;',
            '            background-color: white;',
            '            padding: 20px;',
            '            border-radius: 8px;',
            '            box-shadow: 0 2px 10px rgba(0,0,0,0.1);',
            '        }',
            '        h1 {',
            '            text-align: center;',
            '            color: #333;',
            '            margin-bottom: 30px;',
            '        }',
            '        .page-section {',
            '            margin-bottom: 40px;',
            '            border: 2px solid #ddd;',
            '            border-radius: 8px;',
            '            overflow: hidden;',
            '        }',
            '        .page-header {',
            '            background-color: #4CAF50;',
            '            color: white;',
            '            padding: 15px;',
            '            font-size: 18px;',
            '            font-weight: bold;',
            '        }',
            '        .page-content {',
            '            display: flex;',
            '            min-height: 400px;',
            '        }',
            '        .original-section {',
            '            flex: 1;',
            '            padding: 20px;',
            '            border-right: 2px solid #ddd;',
            '            background-color: #f9f9f9;',
            '        }',
            '        .tables-section {',
            '            flex: 2;',
            '            padding: 20px;',
            '            background-color: white;',
            '        }',
            '        .original-image {',
            '            max-width: 100%;',
            '            height: auto;',
            '            border: 1px solid #ccc;',
            '            border-radius: 4px;',
            '            cursor: pointer;',
            '            transition: transform 0.2s;',
            '        }',
            '        .original-image:hover {',
            '            transform: scale(1.02);',
            '            box-shadow: 0 4px 10px rgba(0,0,0,0.2);',
            '        }',
            '        .table-container {',
            '            margin-bottom: 20px;',
            '        }',
            '        .table-header {',
            '            background-color: #2196F3;',
            '            color: white;',
            '            padding: 10px;',
            '            border-radius: 4px 4px 0 0;',
            '            font-weight: bold;',
            '        }',
            '        .table-image {',
            '            max-width: 100%;',
            '            height: auto;',
            '            border: 1px solid #ddd;',
            '            border-radius: 4px;',
            '            margin-bottom: 10px;',
            '        }',
            '        table {',
            '            width: 100%;',
            '            border-collapse: collapse;',
            '            margin-bottom: 10px;',
            '        }',
            '        th, td {',
            '            border: 1px solid #ddd;',
            '            padding: 8px;',
            '            text-align: left;',
            '            font-size: 12px;',
            '        }',
            '        th {',
            '            background-color: #f2f2f2;',
            '            font-weight: bold;',
            '        }',
            '        tr:nth-child(even) {',
            '            background-color: #f9f9f9;',
            '        }',
            '    </style>',
            '</head>',
            '<body>',
            '    <div class="container">',
            '        <h1>PDF Table Extraction Comparison - Learned Layout</h1>',
            f'        <p><strong>Target Document:</strong> {os.path.basename(self.target_document)}</p>',
            f'        <p><strong>Example Document:</strong> {os.path.basename(self.example_document)}</p>'
        ]
        
        # Add each page
        for result in results:
            html_parts.extend(self._generate_page_section(result))
        
        html_parts.extend([
            '    </div>',
            '</body>',
            '</html>'
        ])
        
        return '\n'.join(html_parts)
    
    def _generate_page_section(self, result: Dict) -> List[str]:
        """Generate HTML section for a single page"""
        # Get original page image
        with fitz.open(self.target_document) as doc:
            page = doc[result['page'] - 1]
            mat = fitz.Matrix(1.5, 1.5)
            pix = page.get_pixmap(matrix=mat)
            orig_img = Image.open(io.BytesIO(pix.tobytes('png')))
            buf = io.BytesIO()
            orig_img.save(buf, format='PNG')
            orig_b64 = base64.b64encode(buf.getvalue()).decode('utf-8')
        
        html_parts = [
            f'        <div class="page-section">',
            f'            <div class="page-header">Page {result["page"]}</div>',
            f'            <div class="page-content">',
            f'                <div class="original-section">',
            f'                    <h3>Original Page</h3>',
            f'                    <img src="data:image/png;base64,{orig_b64}" class="original-image">',
            f'                </div>',
            f'                <div class="tables-section">',
            f'                    <h3>Extracted Table (Learned Layout)</h3>',
            f'                    <div class="table-container">',
            f'                        <div class="table-header">Table: {result["table"]["rows"]} rows × {result["table"]["columns"]} columns</div>',
            f'                        <img src="data:image/png;base64,{result["image_b64"]}" class="table-image">'
        ]
        
        # Add table data
        if result['table']['headers']:
            html_parts.append('                        <table>')
            html_parts.append('                            <thead>')
            html_parts.append('                                <tr>')
            for header in result['table']['headers']:
                html_parts.append(f'                                    <th>{header}</th>')
            html_parts.append('                                </tr>')
            html_parts.append('                            </thead>')
            html_parts.append('                            <tbody>')
            for row in result['table']['data']:
                html_parts.append('                                <tr>')
                for cell in row:
                    html_parts.append(f'                                    <td>{cell}</td>')
                html_parts.append('                                </tr>')
            html_parts.append('                            </tbody>')
            html_parts.append('                        </table>')
        
        html_parts.extend([
            '                    </div>',
            '                </div>',
            '            </div>',
            '        </div>'
        ])
        
        return html_parts

def main():
    """Main function"""
    parser = argparse.ArgumentParser(description='Extract tables from PDF documents using learned layout')
    parser.add_argument('--target', required=True, help='Path to target document')
    parser.add_argument('--example', required=True, help='Path to example document with annotations')
    parser.add_argument('--output', required=True, help='Output directory')
    parser.add_argument('--output-file', help='Output HTML filename')
    
    args = parser.parse_args()
    
    print(f"Target document: {args.target}")
    print(f"Example document: {args.example}")
    print(f"Output directory: {args.output}")
    
    # Create extractor
    extractor = FinalTableExtractor(args.target, args.example, args.output)
    
    # Extract tables with retry logic
    results = extractor.extract_tables_with_retry()
    
    if not results:
        print("No tables extracted. Exiting.")
        return 1
    
    # Generate report
    output_file = extractor.generate_html_report(results, args.output_file)
    
    # Summary
    print(f"\nExtraction completed successfully!")
    print(f"Extracted {len(results)} tables:")
    for result in results:
        print(f"  Page {result['page']}: {result['table']['rows']}×{result['table']['columns']} table")
    print(f"Report saved to: {output_file}")
    
    return 0

if __name__ == "__main__":
    exit(main())
