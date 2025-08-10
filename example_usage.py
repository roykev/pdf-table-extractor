#!/usr/bin/env python3
"""
Example usage of the PDF Table Extraction System
"""

import sys
import os

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from final_table_extractor import FinalTableExtractor

def main():
    """Example usage of the table extractor"""
    
    # Example paths (modify these for your use case)
    target_document = "/home/roy/FS/Dropbox/WORK/Nous/basic/pedrali23-26.pdf"
    example_document = "/home/roy/FS/Dropbox/WORK/Nous/basic/pedrali23.pdf"
    output_directory = "/home/roy/FS/Dropbox/WORK/Nous/basic/output_side_by_side"
    
    print("PDF Table Extraction System - Example Usage")
    print("=" * 50)
    print(f"Target document: {target_document}")
    print(f"Example document: {example_document}")
    print(f"Output directory: {output_directory}")
    print()
    
    # Check if files exist
    if not os.path.exists(target_document):
        print(f"Error: Target document not found: {target_document}")
        return 1
    
    if not os.path.exists(example_document):
        print(f"Error: Example document not found: {example_document}")
        return 1
    
    # Create extractor
    extractor = FinalTableExtractor(target_document, example_document, output_directory)
    
    # Extract tables
    print("Starting table extraction...")
    results = extractor.extract_tables_with_retry()
    
    if not results:
        print("No tables extracted. Exiting.")
        return 1
    
    # Generate report
    print("Generating HTML report...")
    output_file = extractor.generate_html_report(results)
    
    # Summary
    print("\n" + "=" * 50)
    print("EXTRACTION COMPLETED SUCCESSFULLY!")
    print("=" * 50)
    print(f"Extracted {len(results)} tables:")
    for result in results:
        print(f"  Page {result['page']}: {result['table']['rows']}×{result['table']['columns']} table")
    print(f"\nReport saved to: {output_file}")
    print("\nOpen the HTML file in your browser to view the results.")
    
    return 0

if __name__ == "__main__":
    exit(main())
