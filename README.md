# PDF Table Extraction System

A clean, parameterized system for extracting tables from PDF documents using learned layouts and AI-powered analysis.

## Overview

This system extracts tables from PDF documents by:
1. Learning the layout structure from an annotated example document
2. Applying the learned layout to extract tables from target documents
3. Using Kimi VL A3B Thinking AI for accurate table recognition
4. Generating beautiful HTML reports with side-by-side comparisons

## Features

- **Layout Learning**: Automatically learns table positions from annotated example documents
- **Flexible Extraction**: Handles slight variations in table positions between pages
- **AI-Powered**: Uses Kimi VL A3B Thinking for accurate table recognition
- **Retry Logic**: Handles API inconsistencies with automatic retries
- **Beautiful Reports**: Generates professional HTML reports with original pages and extracted tables
- **Parameterized**: No hardcoded file paths - fully configurable

## Installation

1. **Clone the repository**:
   ```bash
   git clone <repository-url>
   cd PDF
   ```

2. **Create virtual environment**:
   ```bash
   python -m venv pdf_extractor_env
   source pdf_extractor_env/bin/activate  # On Windows: pdf_extractor_env\Scripts\activate
   ```

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

4. **Set up API key**:
   - Get an OpenRouter API key from [OpenRouter](https://openrouter.ai/)
   - Add to your `.bashrc` or environment:
     ```bash
     export OPENROUTER_API_KEY="your-api-key-here"
     ```

## Usage

### Basic Usage

```bash
python final_table_extractor.py \
  --target "/path/to/target/document.pdf" \
  --example "/path/to/annotated/example.pdf" \
  --output "/path/to/output/directory"
```

### Advanced Usage

```bash
python final_table_extractor.py \
  --target "/path/to/target/document.pdf" \
  --example "/path/to/annotated/example.pdf" \
  --output "/path/to/output/directory" \
  --output-file "custom_report.html"
```

### Example with Pedrali Documents

```bash
python final_table_extractor.py \
  --target "/home/roy/FS/Dropbox/WORK/Nous/basic/pedrali23-26.pdf" \
  --example "/home/roy/FS/Dropbox/WORK/Nous/basic/pedrali23.pdf" \
  --output "/home/roy/FS/Dropbox/WORK/Nous/basic/output_side_by_side"
```

## How It Works

### 1. Layout Learning
The system analyzes an annotated example document to learn the relative positions of different sections:
- **Section 1**: Sub-category
- **Section 2**: Category  
- **Section 3**: Image
- **Section 4**: Table (main extraction target)
- **Section 5**: Diagrams
- **Section 6**: Colors

### 2. Table Extraction
For each page in the target document:
- Applies the learned table area coordinates
- Crops the table region with margins
- Sends to Kimi VL A3B for AI-powered table recognition
- Retries on failure for consistency

### 3. Report Generation
Creates an HTML report showing:
- Original page images
- Extracted table images
- Structured table data
- Professional styling with hover effects

## File Structure

```
PDF/
├── final_table_extractor.py      # Main extraction script
├── kimi_a3b_simple.py           # Kimi API integration
├── learn_and_apply_layout.py    # Layout learning from annotations
├── run_full_extraction.py       # API key management
├── generate_side_by_side_comparison.py  # HTML report generation
├── pdf_table_extractor.py       # Legacy extractor (for reference)
├── requirements.txt             # Python dependencies
├── README.md                    # This file
└── output_improved/             # Sample output directory
```

## Configuration

### Section Definitions
The system recognizes 6 sections in documents:
- **1**: Sub-category (text)
- **2**: Category (text)  
- **3**: Image
- **4**: Table (main extraction target)
- **5**: Diagrams
- **6**: Colors

### Table Area Parameters
- **Default margins**: 10% expansion around learned table area
- **Image scale**: 2x for high-resolution processing
- **Retry attempts**: 3 attempts per page for consistency

## Output

### HTML Report
The system generates a professional HTML report with:
- **Green page headers** for each page
- **Blue table headers** showing table dimensions
- **Side-by-side layout** with original page and extracted table
- **Hover effects** on images
- **Structured table data** in HTML format

### Sample Output Structure
```
output_directory/
├── document_name_tables_analysis.html    # Main report
└── (other generated files)
```

## Troubleshooting

### Common Issues

1. **"No table area found in template"**
   - The annotation detection failed
   - System will use fallback coordinates
   - Check that example document has proper annotations

2. **"No JSON found in Kimi response"**
   - Kimi API returned incomplete response
   - System will retry automatically
   - Check API key and internet connection

3. **"Failed to extract table after 3 attempts"**
   - All retry attempts failed
   - Check if table area is correct
   - Verify document quality and table visibility

### API Key Issues
- Ensure `OPENROUTER_API_KEY` is set in environment
- Check API key validity and quota
- Verify internet connection

## Dependencies

See `requirements.txt` for complete list. Key dependencies:
- `PyMuPDF` (fitz): PDF processing
- `Pillow` (PIL): Image processing
- `requests`: API communication
- `pandas`: Data manipulation
- `opencv-python`: Image analysis (for annotations)

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request

## License

[Add your license information here]

## Support

For issues and questions:
1. Check the troubleshooting section
2. Review the example usage
3. Open an issue on GitHub

## Future Improvements

- [ ] Support for more document types
- [ ] Automatic annotation detection improvements
- [ ] Export to Excel/CSV formats
- [ ] Batch processing capabilities
- [ ] Web interface
- [ ] Support for other AI providers 