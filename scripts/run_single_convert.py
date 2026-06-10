#!/usr/bin/env python3
"""Convert a single Review XML v1 file to v2 and compare with expected output."""
import sys
import types
import os

sys.path.insert(0, 'services/icc-xml-api')

# Bypass app.pipeline.__init__ (imports orchestrator → langgraph)
app_pkg = types.ModuleType('app')
app_pkg.__path__ = ['services/icc-xml-api/app']
sys.modules['app'] = app_pkg

app_pipeline = types.ModuleType('app.pipeline')
app_pipeline.__path__ = ['services/icc-xml-api/app/pipeline']
sys.modules['app.pipeline'] = app_pipeline

from lxml import etree
from app.models import CINode, NodeType
from app.utils.id_transformer import IDTransformer
from app.utils.skeleton_builder import SkeletonBuilder
from app.utils.metadata_extractor import MetadataExtractor
from app.utils.titlegroup_builder import TitlegroupBuilder
from app.utils.table_transformer import TableTransformer
from app.utils.change_tracker import ChangeTracker

# Now import transformer
import importlib.util
spec = importlib.util.spec_from_file_location(
    'app.pipeline.transformer', 'services/icc-xml-api/app/pipeline/transformer.py'
)
tf_mod = importlib.util.module_from_spec(spec)
sys.modules['app.pipeline.transformer'] = tf_mod
spec.loader.exec_module(tf_mod)

XMLTransformer = tf_mod.XMLTransformer

# Minimal empty classified tree
empty_root = CINode(
    node_id='root',
    node_type=NodeType.STRUCTURAL,
    source_tag='html',
    source_attrs={},
    children=[]
)

# Paths
v1_path = 'Review/IGCC2018P2/IGCC2018P2.xml'
expected_path = 'IGCC2018P2/IGCC2018P2.xml'
output_path = 'Review/IGCC2018P2/IGCC2018P2.icc-v2-test.xml'

basename = os.path.basename(v1_path)

print(f'Converting: {v1_path}')
try:
    tree = etree.parse(v1_path)
    transformer = XMLTransformer(source_file_name=basename)
    result = transformer.transform_v2(tree, empty_root)

    xml_bytes = etree.tostring(result, pretty_print=True, xml_declaration=True, encoding='UTF-8')
    with open(output_path, 'wb') as f:
        f.write(xml_bytes)
    print(f'  OK -> {output_path}')
    print(f'  Output size: {len(xml_bytes)} bytes')
except Exception as e:
    import traceback
    print(f'  ERROR: {e}')
    traceback.print_exc()
    sys.exit(1)

# Now compare with expected output
print(f'\n{"="*60}')
print(f'COMPARISON: Generated vs Expected')
print(f'{"="*60}')

# Parse both files
generated_tree = etree.parse(output_path)
expected_tree = etree.parse(expected_path)

gen_root = generated_tree.getroot()
exp_root = expected_tree.getroot()

# Helper to strip namespace
def strip_ns(tag):
    if '}' in tag:
        return tag.split('}', 1)[1]
    return tag

def count_elements(root):
    """Count all element types in a tree."""
    counts = {}
    for elem in root.iter():
        tag = strip_ns(elem.tag)
        counts[tag] = counts.get(tag, 0) + 1
    return counts

gen_counts = count_elements(gen_root)
exp_counts = count_elements(exp_root)

# Collect all tags
all_tags = sorted(set(list(gen_counts.keys()) + list(exp_counts.keys())))

print(f'\n{"Tag":<35} {"Generated":>10} {"Expected":>10} {"Diff":>10} {"Status":>8}')
print(f'{"-"*35} {"-"*10} {"-"*10} {"-"*10} {"-"*8}')

mismatches = []
for tag in all_tags:
    gen = gen_counts.get(tag, 0)
    exp = exp_counts.get(tag, 0)
    diff = gen - exp
    status = "✅" if diff == 0 else "❌"
    if diff != 0:
        mismatches.append((tag, gen, exp, diff))
    print(f'{tag:<35} {gen:>10} {exp:>10} {diff:>+10} {status:>8}')

print(f'\n{"="*60}')
print(f'Total tags compared: {len(all_tags)}')
print(f'Matching: {len(all_tags) - len(mismatches)}')
print(f'Mismatches: {len(mismatches)}')
print(f'{"="*60}')

if mismatches:
    print(f'\n⚠️  MISMATCHED ELEMENTS:')
    for tag, gen, exp, diff in mismatches:
        direction = "MORE" if diff > 0 else "FEWER"
        print(f'  {tag}: {gen} generated vs {exp} expected ({abs(diff)} {direction})')

# --- Deeper structural comparison ---
print(f'\n{"="*60}')
print(f'STRUCTURAL COMPARISON')
print(f'{"="*60}')

# Compare top-level structure
def get_structure(root, depth=3, prefix=""):
    """Get element structure to a given depth."""
    lines = []
    tag = strip_ns(root.tag)
    attrs = dict(root.attrib)
    id_val = attrs.get('id', '')
    lines.append(f"{prefix}{tag}" + (f" id='{id_val}'" if id_val else ""))
    if depth > 0:
        for child in root:
            if isinstance(child.tag, str):  # skip comments/PI
                lines.extend(get_structure(child, depth-1, prefix + "  "))
    return lines

gen_struct = get_structure(gen_root, depth=2)
exp_struct = get_structure(exp_root, depth=2)

print(f'\nGenerated top structure ({len(gen_struct)} nodes):')
for line in gen_struct[:50]:
    print(f'  [GEN] {line}')
if len(gen_struct) > 50:
    print(f'  ... ({len(gen_struct) - 50} more)')

print(f'\nExpected top structure ({len(exp_struct)} nodes):')
for line in exp_struct[:50]:
    print(f'  [EXP] {line}')
if len(exp_struct) > 50:
    print(f'  ... ({len(exp_struct) - 50} more)')

# Compare IDs
def get_all_ids(root):
    ids = []
    for elem in root.iter():
        id_val = elem.get('id')
        if id_val:
            ids.append(id_val)
    return ids

gen_ids = set(get_all_ids(gen_root))
exp_ids = set(get_all_ids(exp_root))

only_gen = gen_ids - exp_ids
only_exp = exp_ids - gen_ids
common = gen_ids & exp_ids

print(f'\n{"="*60}')
print(f'ID COMPARISON')
print(f'{"="*60}')
print(f'Generated IDs: {len(gen_ids)}')
print(f'Expected IDs: {len(exp_ids)}')
print(f'Common IDs: {len(common)}')
print(f'Only in generated: {len(only_gen)}')
print(f'Only in expected: {len(only_exp)}')

if only_gen:
    print(f'\n  IDs only in GENERATED (first 30):')
    for id_val in sorted(only_gen)[:30]:
        print(f'    + {id_val}')
    if len(only_gen) > 30:
        print(f'    ... ({len(only_gen) - 30} more)')

if only_exp:
    print(f'\n  IDs only in EXPECTED (first 30):')
    for id_val in sorted(only_exp)[:30]:
        print(f'    - {id_val}')
    if len(only_exp) > 30:
        print(f'    ... ({len(only_exp) - 30} more)')

# Compare specific important elements
print(f'\n{"="*60}')
print(f'KEY ELEMENT CHECKS')
print(f'{"="*60}')

# Check def-lists (sub definition lists - feedback item #1)
gen_def_lists = len([e for e in gen_root.iter() if strip_ns(e.tag) == 'def-list'])
exp_def_lists = len([e for e in exp_root.iter() if strip_ns(e.tag) == 'def-list'])
print(f'def-list elements: generated={gen_def_lists}, expected={exp_def_lists} {"✅" if gen_def_lists == exp_def_lists else "❌"}')

# Check emphasis (italics - feedback item #2)
gen_emphasis = len([e for e in gen_root.iter() if strip_ns(e.tag) == 'emphasis'])
exp_emphasis = len([e for e in exp_root.iter() if strip_ns(e.tag) == 'emphasis'])
print(f'emphasis elements: generated={gen_emphasis}, expected={exp_emphasis} {"✅" if gen_emphasis == exp_emphasis else "❌"}')

# Check br elements (content_newline_inside_td - feedback item #3)
gen_br = len([e for e in gen_root.iter() if strip_ns(e.tag) == 'br'])
exp_br = len([e for e in exp_root.iter() if strip_ns(e.tag) == 'br'])
print(f'br elements: generated={gen_br}, expected={exp_br} {"✅" if gen_br == exp_br else "❌"}')

# Check xref elements (links in titles - feedback item #4)
gen_xref = len([e for e in gen_root.iter() if strip_ns(e.tag) == 'xref'])
exp_xref = len([e for e in exp_root.iter() if strip_ns(e.tag) == 'xref'])
print(f'xref elements: generated={gen_xref}, expected={exp_xref} {"✅" if gen_xref == exp_xref else "❌"}')

# Check url elements
gen_url = len([e for e in gen_root.iter() if strip_ns(e.tag) == 'url'])
exp_url = len([e for e in exp_root.iter() if strip_ns(e.tag) == 'url'])
print(f'url elements: generated={gen_url}, expected={exp_url} {"✅" if gen_url == exp_url else "❌"}')

# Check tables
gen_tables = len([e for e in gen_root.iter() if strip_ns(e.tag) in ('table', 'informal-table')])
exp_tables = len([e for e in exp_root.iter() if strip_ns(e.tag) in ('table', 'informal-table')])
print(f'table/informal-table: generated={gen_tables}, expected={exp_tables} {"✅" if gen_tables == exp_tables else "❌"}')

# Check term elements
gen_terms = len([e for e in gen_root.iter() if strip_ns(e.tag) == 'term'])
exp_terms = len([e for e in exp_root.iter() if strip_ns(e.tag) == 'term'])
print(f'term elements: generated={gen_terms}, expected={exp_terms} {"✅" if gen_terms == exp_terms else "❌"}')

# Check publication-ref
gen_pubref = len([e for e in gen_root.iter() if strip_ns(e.tag) == 'publication-ref'])
exp_pubref = len([e for e in exp_root.iter() if strip_ns(e.tag) == 'publication-ref'])
print(f'publication-ref: generated={gen_pubref}, expected={exp_pubref} {"✅" if gen_pubref == exp_pubref else "❌"}')

# Check section elements
gen_sections = len([e for e in gen_root.iter() if strip_ns(e.tag) == 'section'])
exp_sections = len([e for e in exp_root.iter() if strip_ns(e.tag) == 'section'])
print(f'section elements: generated={gen_sections}, expected={exp_sections} {"✅" if gen_sections == exp_sections else "❌"}')

# Check img elements
gen_img = len([e for e in gen_root.iter() if strip_ns(e.tag) == 'img'])
exp_img = len([e for e in exp_root.iter() if strip_ns(e.tag) == 'img'])
print(f'img elements: generated={gen_img}, expected={exp_img} {"✅" if gen_img == exp_img else "❌"}')

# Check sup elements
gen_sup = len([e for e in gen_root.iter() if strip_ns(e.tag) == 'sup'])
exp_sup = len([e for e in exp_root.iter() if strip_ns(e.tag) == 'sup'])
print(f'sup elements: generated={gen_sup}, expected={exp_sup} {"✅" if gen_sup == exp_sup else "❌"}')

# Check sub elements
gen_sub = len([e for e in gen_root.iter() if strip_ns(e.tag) == 'sub'])
exp_sub = len([e for e in exp_root.iter() if strip_ns(e.tag) == 'sub'])
print(f'sub elements: generated={gen_sub}, expected={exp_sub} {"✅" if gen_sub == exp_sub else "❌"}')

print(f'\n{"="*60}')
print(f'DONE')
print(f'{"="*60}')
