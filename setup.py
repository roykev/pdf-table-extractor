#!/usr/bin/env python3
"""
Setup script for PDF Table Extractor
"""

from setuptools import setup, find_packages
import os

# Read the README file
def read_readme():
    with open("README.md", "r", encoding="utf-8") as fh:
        return fh.read()

# Read requirements
def read_requirements():
    with open("requirements.txt", "r", encoding="utf-8") as fh:
        return [line.strip() for line in fh if line.strip() and not line.startswith("#")]

setup(
    name="pdf-table-extractor",
    version="1.0.0",
    author="PDF Table Extractor",
    author_email="your.email@example.com",
    description="A comprehensive tool for extracting tables from PDF documents and organizing them in multi-page output formats",
    long_description=read_readme(),
    long_description_content_type="text/markdown",
    url="https://github.com/yourusername/pdf-table-extractor",
    packages=find_packages(),
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Developers",
        "Intended Audience :: Science/Research",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.7",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Topic :: Scientific/Engineering :: Information Analysis",
        "Topic :: Software Development :: Libraries :: Python Modules",
        "Topic :: Text Processing :: Markup",
    ],
    python_requires=">=3.7",
    install_requires=read_requirements(),
    entry_points={
        "console_scripts": [
            "pdf-table-extractor=pdf_table_extractor:main",
        ],
    },
    keywords="pdf, table, extraction, data, analysis, report, excel, word",
    project_urls={
        "Bug Reports": "https://github.com/yourusername/pdf-table-extractor/issues",
        "Source": "https://github.com/yourusername/pdf-table-extractor",
        "Documentation": "https://github.com/yourusername/pdf-table-extractor#readme",
    },
) 