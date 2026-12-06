#!/usr/bin/env python3
"""Extract and analyze APK structure"""
import zipfile
import os
import json

APK_PATH = r"D:\Projects\waze\waze.apk"
OUTPUT_DIR = r"D:\Projects\waze\analysis"
STRUCTURE_PATH = os.path.join(OUTPUT_DIR, "apk_structure.txt")

os.makedirs(OUTPUT_DIR, exist_ok=True)

with zipfile.ZipFile(APK_PATH) as zf:
    files = zf.namelist()
    
    # Print structure
    with open(STRUCTURE_PATH, "w", encoding="utf-8") as f:
        for name in files:
            info = zf.getinfo(name)
            size_mb = info.file_size / (1024*1024)
            f.write(f"{name:80s} {info.file_size:>12,} bytes ({size_mb:>8.2f} MB)\n")
    
    # Categorize files
    categories = {
        "Manifest": [],
        "DEX (Code)": [],
        "Native Libs": [],
        "Resources": [],
        "Res/raw": [],
        "Res/xml": [],
        "META-INF": [],
        "Other": []
    }
    
    for name in files:
        if "AndroidManifest" in name:
            categories["Manifest"].append(name)
        elif name.endswith((".dex", ".odex", ".vdex")):
            categories["DEX (Code)"].append(name)
        elif "lib/" in name and name.endswith(".so"):
            categories["Native Libs"].append(name)
        elif name.startswith("res/raw/"):
            categories["Res/raw"].append(name)
        elif name.startswith("res/xml/"):
            categories["Res/xml"].append(name)
        elif name.startswith("res/"):
            categories["Resources"].append(name)
        elif name.startswith("META-INF/"):
            categories["META-INF"].append(name)
        else:
            categories["Other"].append(name)
    
    # Print summary
    print("=" * 80)
    print("APK STRUCTURE SUMMARY")
    print("=" * 80)
    print(f"Total entries: {len(files)}")
    print()
    
    for cat, items in categories.items():
        print(f"\n[{cat}] {len(items)} file(s)")
        if len(items) <= 30:
            for item in items:
                info = zf.getinfo(item)
                print(f"  {item} ({info.file_size:,} bytes)")
        else:
            for item in items[:20]:
                print(f"  {item}")
            print(f"  ... and {len(items) - 20} more")
    
    # Native lib summary
    if categories["Native Libs"]:
        archs = set()
        total_so = 0
        for lib in categories["Native Libs"]:
            archs.add(lib.split("/")[1])
            total_so += zf.getinfo(lib).file_size
        print(f"\nNative architectures: {', '.join(sorted(archs))}")
        print(f"Total native libs: {total_so / (1024*1024):.1f} MB")
    
    # DEX summary
    if categories["DEX (Code)"]:
        total_dex = 0
        for dex in categories["DEX (Code)"]:
            total_dex += zf.getinfo(dex).file_size
        print(f"\nDEX files: {len(categories['DEX (Code)'])}")
        print(f"Total DEX size: {total_dex / (1024*1024):.1f} MB")

print(f"\nFull structure saved to: {STRUCTURE_PATH}")
