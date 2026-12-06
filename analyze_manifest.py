#!/usr/bin/env python3
"""Extract and analyze Android binary XML manifest using string extraction"""
import re
import struct
import sys
from collections import defaultdict

MANIFEST_PATH = r"D:\Projects\waze\analysis\AndroidManifest.xml"
OUTPUT_DIR = r"D:\Projects\waze\analysis"

def extract_strings(data, min_len=3):
    """Extract printable strings from binary data"""
    return re.findall(rb'[\x20-\x7e]{' + str(min_len).encode() + rb',}', data)

def parse_binary_xml_strings(data):
    """
    Try to parse the string table from the binary XML.
    The Android binary XML has a string pool at a known offset.
    """
    # Read magic and chunk size
    if len(data) < 8:
        return []
    
    # The format starts with: chunk_type(2), chunk_header_size(2), string_count(4), 
    # style_count(4), flags(4), strings_start(4), styles_start(4)
    
    offset = 0
    chunk_type = struct.unpack_from('<H', data, offset)[0]
    offset += 4
    string_count = struct.unpack_from('<I', data, offset)[0]
    offset += 4
    style_count = struct.unpack_from('<I', data, offset)[0]
    offset += 4
    flags = struct.unpack_from('<I', data, offset)[0]
    offset += 4
    strings_off = struct.unpack_from('<I', data, offset)[0]
    offset += 4
    
    if string_count == 0 or strings_off == 0:
        return []
    
    is_utf8 = not (flags & 0x1)
    strings = []
    
    string_data_offset = strings_off
    string_base = offset
    
    for i in range(string_count):
        str_off_raw = struct.unpack_from('<I', data, string_data_offset + i*4)[0]
        if str_off_raw == 0:
            strings.append("")
            continue
        
        str_pos = offset + str_off_raw
        if is_utf8:
            u16_len = struct.unpack_from('<H', data, str_pos)[0]
            is_16 = bool(u16_len & 0x8000)
            char_count = u16_len & 0x7fff
            str_start = str_pos + 2
            raw_bytes = data[str_start:str_start + char_count]
            s = raw_bytes.decode('utf-8', errors='replace') if not is_16 else raw_bytes.decode('utf-16-le', errors='replace')
        else:
            char_count = 0
            pos = str_pos
            while pos < len(data) and data[pos] != 0:
                char_count += 1
                pos += 2
            raw_bytes = data[str_pos:str_pos + char_count*2]
            s = raw_bytes.decode('utf-16-le', errors='replace')
        
        strings.append(s)
    
    return strings

def analyze_manifest():
    with open(MANIFEST_PATH, 'rb') as f:
        data = f.read()
    
    # Try to parse string table
    try:
        strings = parse_binary_xml_strings(data)
    except Exception as e:
        print(f"Warning: Could not parse string table: {e}")
        strings = []
    
    if not strings:
        strings = [s.decode('ascii', errors='replace') for s in extract_strings(data)]
    
    # Categorize strings
    manifest_attrs = ['package', 'versionCode', 'versionName', 'minSdkVersion', 'targetSdkVersion']
    components = ['activity', 'service', 'receiver', 'provider']
    permissions = []
    component_names = []
    features = []
    authorities = []
    
    # Look for permission strings (start with android.permission. or com.waze.)
    for s in strings:
        if s.startswith('android.permission.'):
            permissions.append(s)
        elif s.startswith('com.waze.permission'):
            permissions.append(s)
        elif s.startswith('com.google.android.providers') or 'authority' in s.lower():
            authorities.append(s)
    
    # Look for component names (fully qualified class names or dot-prefixed)
    for s in strings:
        if s.startswith('.') and ('Activity' in s or 'Service' in s or 'Receiver' in s or 'Provider' in s or 'Manager' in s):
            component_names.append(s)
        elif s.startswith('com.waze.') and ('Activity' in s or 'Service' in s or 'Receiver' in s or 'Provider' in s):
            component_names.append(s)
        elif 'com.waze' in s and '.' in s and len(s) > 20:
            # Likely a class name
            pass
    
    # Look for features
    for s in strings:
        if s.startswith('android.hardware.') or s.startswith('android.software.'):
            features.append(s)
    
    # Look for intent actions
    intent_actions = []
    for s in strings:
        if s.startswith('android.intent.action.') or s.startswith('android.net.') or 'broadcast' in s.lower():
            intent_actions.append(s)
    
    # Print results
    print("=" * 80)
    print("WAZE MANIFEST ANALYSIS")
    print("=" * 80)
    
    # Package info
    print("\n--- PACKAGE INFO ---")
    for s in strings:
        if s == 'com.waze':
            print(f"Package: com.waze")
            break
    
    # Manifest attributes
    for attr in manifest_attrs:
        # Search for attribute name followed by a value
        for s in strings:
            if attr in s or s.startswith(attr):
                print(f"  {s}")
                break
    
    # Permissions
    print(f"\n--- PERMISSIONS ({len(permissions)}) ---")
    for p in sorted(set(permissions)):
        print(f"  - {p}")
    
    # Features
    print(f"\n--- REQUESTED FEATURES ({len(features)}) ---")
    for f in sorted(set(features)):
        print(f"  - {f}")
    
    # Intent actions
    if intent_actions:
        print(f"\n--- INTENT ACTIONS ({len(intent_actions)}) ---")
        for a in sorted(set(intent_actions))[:50]:
            print(f"  - {a}")
    
    # Component names
    print(f"\n--- COMPONENT CLASS NAMES ({len(component_names)}) ---")
    for c in sorted(set(component_names))[:80]:
        print(f"  - {c}")
    
    # Save detailed analysis
    analysis = {
        "permissions": sorted(set(permissions)),
        "features": sorted(set(features)),
        "components": sorted(set(component_names)),
        "intent_actions": sorted(set(intent_actions)),
        "authorities": sorted(set(authorities)),
    }
    
    import json
    out_path = f"{OUTPUT_DIR}\\manifest_analysis.json"
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(analysis, f, indent=2, ensure_ascii=False)
    print(f"\nDetailed analysis saved to: {out_path}")

if __name__ == '__main__':
    analyze_manifest()
