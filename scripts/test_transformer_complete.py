#!/usr/bin/env python3
"""
Quick test to verify XMLTransformer is complete and functional.
Tests that all required attributes and methods exist.
"""

import sys
sys.path.insert(0, 'services/icc-xml-api')

def test_transformer_complete():
    """Test that transformer has all required components."""
    
    print("=" * 60)
    print("Testing XMLTransformer Completeness")
    print("=" * 60)
    
    try:
        from app.pipeline.transformer import XMLTransformer
        print("✅ Transformer import successful")
    except Exception as e:
        print(f"❌ Import failed: {e}")
        return False
    
    # Test class attributes
    print("\n📋 Checking class attributes...")
    required_attrs = {
        'ICC_NAMESPACE': 'https://schema.iccsafe.org/book/schema/1.0',
        'XML_V2_NAMESPACE': 'https://schema.iccsafe.org/book/schema/1.0',
        'NAMESPACES': dict,
    }
    
    for attr_name, expected_value in required_attrs.items():
        if not hasattr(XMLTransformer, attr_name):
            print(f"❌ Missing class attribute: {attr_name}")
            return False
        
        actual_value = getattr(XMLTransformer, attr_name)
        
        if isinstance(expected_value, type):
            if not isinstance(actual_value, expected_value):
                print(f"❌ {attr_name} wrong type: {type(actual_value)}")
                return False
        elif actual_value != expected_value:
            print(f"❌ {attr_name} wrong value: {actual_value}")
            return False
        
        print(f"   ✅ {attr_name}: OK")
    
    # Test instance creation
    print("\n🔧 Testing instance creation...")
    try:
        transformer = XMLTransformer(source_file_name="test.xml")
        print("   ✅ Instance created successfully")
    except Exception as e:
        print(f"   ❌ Instance creation failed: {e}")
        return False
    
    # Test instance methods
    print("\n📝 Checking instance methods...")
    required_methods = [
        'transform',
        'transform_and_update_references',
        'save_to_file',
        'get_statistics',
        '_transform_node',
        '_get_target_element_name',
        '_set_classification_attributes',
        '_add_title_element',
        '_transform_image',
        '_transform_table',
        '_transform_list',
        '_update_references',
    ]
    
    for method_name in required_methods:
        if not hasattr(transformer, method_name):
            print(f"   ❌ Missing method: {method_name}")
            return False
        if not callable(getattr(transformer, method_name)):
            print(f"   ❌ {method_name} is not callable")
            return False
        print(f"   ✅ {method_name}")
    
    # Test helper classes
    print("\n🔨 Checking helper utilities...")
    helpers = [
        ('skeleton_builder', 'SkeletonBuilder'),
        ('metadata_extractor', 'MetadataExtractor'),
        ('titlegroup_builder', 'TitlegroupBuilder'),
        ('table_transformer', 'TableTransformer'),
        ('id_transformer', 'IDTransformer'),
    ]
    
    for attr_name, class_name in helpers:
        if not hasattr(transformer, attr_name):
            print(f"   ❌ Missing helper: {attr_name}")
            return False
        print(f"   ✅ {attr_name} ({class_name})")
    
    print("\n" + "=" * 60)
    print("✅ ALL TESTS PASSED - Transformer is complete!")
    print("=" * 60)
    return True

if __name__ == "__main__":
    success = test_transformer_complete()
    sys.exit(0 if success else 1)
