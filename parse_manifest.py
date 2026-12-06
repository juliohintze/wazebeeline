#!/usr/bin/env python3
"""
Parse Android Binary XML (AndroidManifest.xml)
Based on axmlparser implementation
"""
import struct
import sys
import xml.etree.ElementTree as ET

class BinaryXMLParser:
    def __init__(self, data):
        self.data = data
        self.pos = 0
    
    def read(self, size):
        result = self.data[self.pos:self.pos + size]
        self.pos += size
        return result
    
    def read_u32(self):
        val = struct.unpack_from('<I', self.data, self.pos)[0]
        self.pos += 4
        return val
    
    def read_u16(self):
        val = struct.unpack_from('<H', self.data, self.pos)[0]
        self.pos += 2
        return val
    
    def read_string(self, idx, strings):
        if idx < 0:
            return None
        return strings[idx]
    
    def parse_strings(self, offset, count):
        base = offset
        str_offsets = []
        style_offsets = []
        for i in range(count):
            str_offsets.append(base + self.read_u32())
            style_offsets.append(base + self.read_u32())
        
        strings = []
        for i in range(count):
            start = str_offsets[i]
            end = str_offsets[i+1] if i+1 < len(str_offsets) else len(self.data)
            length = struct.unpack_from('<H', self.data, start)[0]
            is_utf16 = (length & 0x8000) != 0
            length &= 0x7FFF
            start += 2
            if is_utf16:
                s = self.data[start:start + length*2].decode('utf-16-le', errors='replace')
            else:
                s = self.data[start:start + length].decode('utf-8', errors='replace')
            strings.append(s)
        
        return strings
    
    def parse(self):
        # Check magic
        magic = self.read_u32()
        if magic != 0x30840001 and magic != 0x30850001:
            print(f"Unknown magic: {hex(magic)}")
            return None
        
        chunk_size = self.read_u32()
        
        # Parse string block
        string_block_offset = self.pos
        str_count = self.read_u32()
        style_count = self.read_u32()
        flags = self.read_u32()
        str_off = self.read_u32()
        style_off = self.read_u32()
        
        strings = self.parse_strings(string_block_offset + str_off, str_count)
        
        # Parse XML
        root_tag = None
        xml = []
        
        while self.pos < string_block_offset + chunk_size:
            chunk_type = self.read_u16()
            chunk_bytes = self.read_u16()
            
            if chunk_type == 0x0100:  # Start namespace
                self.pos += 12
            elif chunk_type == 0x0101:  # End namespace
                self.pos += 12
            elif chunk_type == 0x0102:  # Start element
                namespace = self.read_u32()
                name = self.read_u32()
                attr_start = self.read_u32()
                attr_size = self.read_u32()
                flag = self.read_u16()
                self.pos += 2  # unused
                
                tag_name = self.read_string(name, strings)
                
                # Read attributes
                attrs = {}
                for i in range(attr_size // 12):
                    attr_ns = self.read_u32()
                    attr_name = self.read_u32()
                    attr_value = self.read_u32()
                    raw_attr_value = self.read_u32()
                    
                    attr_name_str = self.read_string(attr_name, strings)
                    attr_value_str = self.read_string(attr_value, strings)
                    
                    if attr_name_str:
                        attrs[attr_name_str] = attr_value_str
                
                xml.append(('start', tag_name, attrs))
            elif chunk_type == 0x0103:  # End element
                namespace = self.read_u32()
                name = self.read_u32()
                tag_name = self.read_string(name, strings)
                xml.append(('end', tag_name, {}))
            elif chunk_type == 0x0104:  # CData
                self.pos += 8
            else:
                self.pos += chunk_bytes - 8
        
        return xml


def xml_to_tree(xml_entries):
    """Convert parsed XML entries to a tree structure"""
    root = None
    stack = []
    
    for entry_type, tag, attrs in xml_entries:
        if entry_type == 'start':
            node = {'tag': tag, 'attrs': attrs, 'children': []}
            if stack:
                stack[-1]['children'].append(node)
            else:
                root = node
            stack.append(node)
        elif entry_type == 'end':
            if stack:
                stack.pop()
    
    return root


def print_permissions(tree):
    """Extract permissions from the manifest"""
    print("=" * 80)
    print("PERMISSIONS")
    print("=" * 80)
    
    perms = []
    uses_perms = []
    
    for child in tree.get('children', []):
        if child['tag'] == 'uses-permission':
            perm = child['attrs'].get('name', '')
            uses_perms.append(perm)
        elif child['tag'] == 'permission':
            perm = child['attrs'].get('name', '')
            prot = child['attrs'].get('protectionLevel', '')
            perms.append((perm, prot))
    
    print(f"\nUses Permissions ({len(uses_perms)}):")
    for p in sorted(uses_perms):
        print(f"  - {p}")
    
    print(f"\nDeclared Permissions ({len(perms)}):")
    for p, prot in sorted(perms):
        print(f"  - {p} (protectionLevel: {prot})")
    
    return uses_perms, perms


def print_components(tree):
    """Extract components from the manifest"""
    print("\n" + "=" * 80)
    print("APPLICATION COMPONENTS")
    print("=" * 80)
    
    app = None
    for child in tree.get('children', []):
        if child['tag'] == 'application':
            app = child
            break
    
    if not app:
        print("No <application> tag found")
        return
    
    activities = []
    services = []
    receivers = []
    providers = []
    
    for child in app.get('children', []):
        if child['tag'] == 'activity':
            activities.append(child['attrs'])
        elif child['tag'] == 'activity-alias':
            activities.append(child['attrs'])
        elif child['tag'] == 'service':
            services.append(child['attrs'])
        elif child['tag'] == 'receiver':
            receivers.append(child['attrs'])
        elif child['tag'] == 'provider':
            providers.append(child['attrs'])
    
    print(f"\nActivities ({len(activities)}):")
    for a in activities:
        name = a.get('name', '?')
        print(f"  - {name}")
    
    print(f"\nServices ({len(services)}):")
    for s in services:
        name = s.get('name', '?')
        exported = s.get('exported', '?')
        print(f"  - {name} (exported={exported})")
    
    print(f"\nBroadcast Receivers ({len(receivers)}):")
    for r in receivers:
        name = r.get('name', '?')
        exported = r.get('exported', '?')
        print(f"  - {name} (exported={exported})")
    
    print(f"\nContent Providers ({len(providers)}):")
    for p in providers:
        name = p.get('name', '?')
        exported = p.get('exported', '?')
        authorities = p.get('authorities', '?')
        print(f"  - {name} (exported={exported}, authorities={authorities})")


def print_app_info(tree):
    """Extract app-level info"""
    print("\n" + "=" * 80)
    print("MANIFEST INFO")
    print("=" * 80)
    
    for child in tree.get('children', []):
        if child['tag'] == 'manifest':
            print(f"  package: {child['attrs'].get('package', '?')}")
            print(f"  versionCode: {child['attrs'].get('versionCode', '?')}")
            print(f"  versionName: {child['attrs'].get('versionName', '?')}")
            print(f"  minSdkVersion: {child['attrs'].get('minSdkVersion', '?')}")
            print(f"  targetSdkVersion: {child['attrs'].get('targetSdkVersion', '?')}")
            print(f"  installLocation: {child['attrs'].get('installLocation', '?')}")
            
            app = None
            for c in child.get('children', []):
                if c['tag'] == 'application':
                    app = c
                    break
            
            if app:
                print(f"  app: label={app['attrs'].get('label', '?')}")
                print(f"  app: icon={app['attrs'].get('icon', '?')}")
                print(f"  app: theme={app['attrs'].get('theme', '?')}")
                print(f"  app: allowBackup={app['attrs'].get('allowBackup', '?')}")
                print(f"  app: fullBackupContent={app['attrs'].get('fullBackupContent', '?')}")
                print(f"  app: dataExtractionRules={app['attrs'].get('dataExtractionRules', '?')}")


def print_features(tree):
    """Extract requested features"""
    print("\n" + "=" * 80)
    print("REQUESTED FEATURES")
    print("=" * 80)
    
    for child in tree.get('children', []):
        if child['tag'] == 'uses-feature':
            name = child['attrs'].get('name', '?')
            req = child['attrs'].get('required', 'true')
            print(f"  - {name} (required={req})")


def main():
    manifest_path = sys.argv[1] if len(sys.argv) > 1 else r"D:\Projects\waze\analysis\AndroidManifest.xml"
    
    with open(manifest_path, 'rb') as f:
        data = f.read()
    
    parser = BinaryXMLParser(data)
    xml = parser.parse()
    
    if xml is None:
        print("Failed to parse manifest")
        return
    
    tree = xml_to_tree(xml)
    
    print_app_info(tree)
    print_permissions(tree)
    print_features(tree)
    print_components(tree)
    
    # Save tree as JSON for further analysis
    import json
    out_path = manifest_path.replace('.xml', '_parsed.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(tree, f, indent=2, ensure_ascii=False)
    print(f"\nParsed manifest saved to: {out_path}")


if __name__ == '__main__':
    main()
