#!/usr/bin/env python3
"""Re-convert all Review/ XML v1 files to v2 using updated transformer."""
import sys
import types
import os
import glob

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

results = {}
errors = {}

for v1_path in sorted(glob.glob('Review/*/*.xml')):
    if 'icc-v2' in v1_path:
        continue
    basename = os.path.basename(v1_path)
    dirname = os.path.dirname(v1_path)
    print(f'Converting: {v1_path}')
    try:
        tree = etree.parse(v1_path)
        transformer = XMLTransformer(source_file_name=basename)
        result = transformer.transform_v2(tree, empty_root)

        out_path = os.path.join(dirname, basename.replace('.xml', '.icc-v2-new.xml'))
        xml_bytes = etree.tostring(result, pretty_print=True, xml_declaration=True, encoding='UTF-8')
        with open(out_path, 'wb') as f:
            f.write(xml_bytes)

        results[basename] = out_path
        print(f'  OK -> {out_path}')
    except Exception as e:
        import traceback
        errors[basename] = str(e)
        print(f'  ERROR: {e}')
        traceback.print_exc()

print(f'\n{"="*60}')
print(f'Summary: {len(results)} success, {len(errors)} errors')
print(f'{"="*60}')
if errors:
    for k, v in errors.items():
        print(f'  FAILED: {k}: {v}')
