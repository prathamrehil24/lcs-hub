# AI Learning and Accuracy Guide

## 🏗 Where AI Is (and Is Not) Used in This Pipeline

The 6-stage pipeline uses AI **only in Stage 3 (Classify)**:

| Stage | Name | AI? | Why |
|-------|------|-----|-----|
| 1 | Parse | No | Deterministic lxml parsing |
| 2 | Normalize | No | Deterministic CI tree building |
| **3** | **Classify** | **Yes — GPT-5 Mini** | Structural decisions require semantic understanding |
| 4 | Transform | No | Deterministic lxml tree building |
| **5** | **Enrich** | **No — Rule-based** | All 4 edge cases are regex/XPath deterministic |
| 6 | Validate | No | XSD + Schematron deterministic |

### Why Stage 5 (Enrich) Does NOT Use AI

Stage 5 was originally designed to use AI. This was rejected for a critical reason:

**Self-consistency bias**: The same model that classified nodes in Stage 3 would validate
its own output in Stage 5. A model tends to agree with its own prior decisions — it
would systematically fail to catch the same errors it introduced, giving false confidence.

Additionally, all 4 enrichment rules are fully deterministic (regex + XPath), so AI
would only add cost and non-determinism with no accuracy benefit.

---

## 🎯 Understanding AI Classification in This Pipeline

### The Hard Truth: **LLMs Are NOT 100% Accurate**

Your system uses **Claude Sonnet 4** (or similar LLM) via API. Here's what you need to know:

1. **No model is 100% accurate** - LLMs are probabilistic, not deterministic
2. **Expected accuracy**: 85-95% for well-defined tasks like yours
3. **Errors will happen** - especially on edge cases, ambiguous content, or unusual formatting
4. **You CANNOT retrain the base model** - Claude is owned by Anthropic, not you

---

## 🤔 Why Can't We Train The Model?

### **API-Based Models (What You're Using)**

```
You ──(API call)──> Company Proxy ──> Claude Sonnet 4 (Anthropic's servers)
                                      ↑
                                      You DON'T control this!
```

**Limitations:**
- ❌ Cannot retrain the base model (owned by Anthropic)
- ❌ Cannot fine-tune via API (requires custom deployment)
- ❌ Model doesn't "remember" previous conversations
- ❌ Each API call is stateless (no learning between calls)

**What You CAN Control:**
- ✅ The **prompt** you send (most important!)
- ✅ **Examples** in the prompt (few-shot learning)
- ✅ **Context** you provide
- ✅ **Validation** and human-in-the-loop
- ✅ **Golden dataset** of correct examples

---

## 🚀 How to Improve Accuracy (Practical Solutions)

### **Strategy 1: Few-Shot Learning (Add Examples to Prompts)**

**Current State:** Your classifier sends a generic prompt
**Improvement:** Add real examples of correct classifications

**Example:**

```python
# backend/app/pipeline/classifier.py

CLASSIFICATION_PROMPT = """You are an expert in ICC building code XML conversion.

**EXAMPLES OF CORRECT CLASSIFICATIONS:**

Example 1 - Chapter:
Input: {
  "source_tag": "section",
  "source_classes": ["chapter"],
  "title_info": {"label": "CHAPTER", "number": "1", "title": "SCOPE AND ADMINISTRATION"},
  "nesting_level": 1
}
Output: {
  "target_element": "level-1",
  "role": "chapter",
  "disp_level": "1",
  "confidence": 0.98
}

Example 2 - Section:
Input: {
  "source_tag": "section",
  "source_classes": ["section"],
  "title_info": {"label": "SECTION", "number": "101", "title": "General"},
  "nesting_level": 2
}
Output: {
  "target_element": "level-2",
  "role": "section",
  "disp_level": "2",
  "confidence": 0.95
}

Example 3 - Subsection:
Input: {
  "source_tag": "div",
  "source_classes": ["subsection"],
  "title_info": {"number": "101.1", "title": "Scope"},
  "nesting_level": 3
}
Output: {
  "target_element": "level-3",
  "role": "subsection",
  "disp_level": "3",
  "confidence": 0.92
}

Now classify these elements following the same pattern:
[... your actual elements ...]
"""
```

**Impact:** Can improve accuracy by 10-20%!

---

### **Strategy 2: Golden Dataset + RAG (Retrieval-Augmented Generation)**

**Concept:** Build a library of correctly classified examples, inject relevant ones into each prompt

**Architecture:**

```
┌─────────────────────────────────────────────────────────────┐
│                     Golden Dataset                          │
│  (Human-validated correct classifications)                 │
│                                                             │
│  - AISC90220W2019P1.xml → 1,495 nodes → VERIFIED ✓         │
│  - IBC2018.xml → 2,340 nodes → VERIFIED ✓                  │
│  - IRC2021.xml → 1,876 nodes → VERIFIED ✓                  │
└─────────────────────────────────────────────────────────────┘
         ↓
    [Embedding Model]  ← Convert to vectors
         ↓
┌─────────────────────────────────────────────────────────────┐
│              Vector Database (ChromaDB / FAISS)             │
│  Fast similarity search: "Find 5 most similar examples"    │
└─────────────────────────────────────────────────────────────┘
         ↓
┌─────────────────────────────────────────────────────────────┐
│  New Document Upload → Extract 1 node                      │
│  Query: "section, classes=['section'], level=2"            │
│  Returns: 5 most similar nodes from golden dataset         │
└─────────────────────────────────────────────────────────────┘
         ↓
┌─────────────────────────────────────────────────────────────┐
│            Enhanced Prompt to Claude                        │
│  CLASSIFICATION_PROMPT                                      │
│  + 5 similar examples from golden dataset                  │
│  + The node to classify                                    │
└─────────────────────────────────────────────────────────────┘
         ↓
    [Claude Sonnet 4] → More accurate classification!
```

**Implementation Steps:**

1. **Create golden_examples/ folder:**
   ```bash
   mkdir -p backend/golden_examples
   ```

2. **Store validated classifications:**
   ```json
   // backend/golden_examples/validated_classifications.json
   [
     {
       "source_doc": "AISC90220W2019P1.xml",
       "node_id": "n000001",
       "source_tag": "section",
       "source_classes": ["chapter"],
       "title_info": {"label": "CHAPTER", "number": "1", "title": "SCOPE"},
       "nesting_level": 1,
       "classification": {
         "target_element": "level-1",
         "role": "chapter",
         "disp_level": "1"
       },
       "validated_by": "human",
       "validated_at": "2026-05-14"
     },
     ...
   ]
   ```

3. **Build similarity search:**
   ```python
   # backend/app/services/golden_examples.py
   from sentence_transformers import SentenceTransformer
   import numpy as np
   
   class GoldenExampleRetriever:
       def __init__(self):
           self.model = SentenceTransformer('all-MiniLM-L6-v2')
           self.golden_examples = self.load_golden_examples()
           self.embeddings = self.compute_embeddings()
       
       def find_similar(self, node: CINode, top_k: int = 5):
           """Find top_k most similar golden examples"""
           query_text = self.node_to_text(node)
           query_embedding = self.model.encode([query_text])[0]
           
           # Compute cosine similarity
           similarities = np.dot(self.embeddings, query_embedding)
           top_indices = np.argsort(similarities)[-top_k:][::-1]
           
           return [self.golden_examples[i] for i in top_indices]
   ```

4. **Enhance classifier with examples:**
   ```python
   # backend/app/pipeline/classifier.py
   from app.services.golden_examples import GoldenExampleRetriever
   
   class AIClassifier:
       def __init__(self):
           # ... existing code ...
           self.golden_retriever = GoldenExampleRetriever()
       
       async def classify_batch_async(self, nodes: List[CINode]):
           # Find similar examples for first node in batch
           similar_examples = self.golden_retriever.find_similar(nodes[0], top_k=3)
           
           # Build enhanced prompt
           examples_text = self.format_examples(similar_examples)
           full_prompt = (
               self.CLASSIFICATION_PROMPT +
               "\n\n**SIMILAR EXAMPLES FROM VALIDATED DOCUMENTS:**\n" +
               examples_text +
               "\n\n**ELEMENTS TO CLASSIFY:**\n" +
               elements_json
           )
           
           # Send to Claude with examples!
           response = await self.async_client.chat.completions.create(
               model=self.model,
               messages=[{"role": "user", "content": full_prompt}],
               ...
           )
   ```

**Benefits:**
- 🎯 **Much higher accuracy** (90-98%)
- 📚 Learns from YOUR specific documents
- 🔄 Improves over time as you validate more examples
- 💰 No extra API costs (examples are just text)

---

### **Strategy 3: Human-in-the-Loop Validation**

**Concept:** Human reviews classifications, corrections are saved as golden examples

**Workflow:**

```
1. Upload XML → AI Classifies → Save to cache
                      ↓
2. Human reviews via UI → Flags errors
                      ↓
3. Human corrects wrong classifications
                      ↓
4. Corrections saved to golden_examples/
                      ↓
5. Next similar document → Uses corrected examples → Better accuracy!
```

**Implementation:**

```python
# backend/app/api/endpoints/validation.py
from fastapi import APIRouter, HTTPException
from app.services.golden_examples import GoldenExampleManager

router = APIRouter()
manager = GoldenExampleManager()

@router.post("/api/validation/correct")
async def correct_classification(
    job_id: str,
    node_id: str,
    correct_classification: NodeClassification
):
    """
    Human corrects a misclassification.
    Saves to golden dataset for future learning.
    """
    # Load original node from job
    original_node = await load_node_from_job(job_id, node_id)
    
    # Save as golden example
    manager.add_golden_example(
        node=original_node,
        correct_classification=correct_classification,
        validated_by="human",
        source_job=job_id
    )
    
    # Delete cache for this file (force reclassification)
    cache_key = get_cache_key_for_job(job_id)
    classification_cache.delete(cache_key)
    
    return {
        "status": "success",
        "message": "Correction saved to golden dataset",
        "golden_examples_count": len(manager.get_all_examples())
    }
```

**Frontend UI:**

```typescript
// frontend/src/components/ValidationReview.tsx
function ClassificationReview({ job }) {
  const [nodes, setNodes] = useState([]);
  
  const handleCorrection = async (nodeId, correctClassification) => {
    await fetch('/api/validation/correct', {
      method: 'POST',
      body: JSON.stringify({
        job_id: job.id,
        node_id: nodeId,
        correct_classification: correctClassification
      })
    });
    
    toast.success('Correction saved! Will improve future classifications.');
  };
  
  return (
    <div>
      {nodes.map(node => (
        <NodeReview
          node={node}
          onCorrect={handleCorrection}
        />
      ))}
    </div>
  );
}
```

---

### **Strategy 4: Confidence Thresholds + Auto-Review**

**Concept:** AI returns confidence scores. Low confidence → Requires human review.

**Current code already has this!** (Line 94 in classifier.py)

```python
# In classifier.py - already returns confidence!
{
  "node_id": "n000001",
  "target_element": "level-1",
  "role": "chapter",
  "disp_level": "1",
  "confidence": 0.95  # ← Already here!
}
```

**Enhancement:**

```python
# backend/app/pipeline/orchestrator.py

def _classify_stage(self, state: ConversionState) -> ConversionState:
    # ... existing classification code ...
    
    # Separate high-confidence vs low-confidence
    high_confidence = []
    needs_review = []
    
    for node in classified_nodes:
        if node.confidence >= 0.85:  # Threshold
            high_confidence.append(node)
        else:
            needs_review.append(node)
            logger.warning(
                f"Low confidence classification for {node.node_id}: "
                f"{node.confidence:.2f} - Flagging for review"
            )
    
    # Save nodes needing review
    state["needs_review"] = needs_review
    state["review_required"] = len(needs_review) > 0
    
    return state
```

**API Response:**

```json
{
  "job_id": "abc-123",
  "status": "completed_with_warnings",
  "review_required": true,
  "nodes_needing_review": 12,
  "total_nodes": 1495,
  "confidence_breakdown": {
    "high (>0.9)": 1324,
    "medium (0.8-0.9)": 159,
    "low (<0.8)": 12
  },
  "review_url": "/review/abc-123"
}
```

---

### **Strategy 5: Prompt Engineering (Iterative Improvement)**

**Method:** Continuously refine prompts based on observed errors

**Example Evolution:**

**Version 1 (Generic):**
```
"Classify these XML elements."
```
→ 75% accuracy

**Version 2 (Add Context):**
```
"You are an ICC building code expert. Classify these XML elements 
for ICC v1 to v2 conversion..."
```
→ 82% accuracy

**Version 3 (Add Examples):**
```
"... Here are 3 examples of correct classifications:
[examples]
Now classify these elements..."
```
→ 88% accuracy

**Version 4 (Add Edge Cases):**
```
"... Watch out for:
- Appendices use level-1, not level-2
- WHERE: lists should have list_type='where'
- Tables in code sections are table_role='code'
[examples]
Now classify..."
```
→ 93% accuracy

**Your current prompt is already good (Version 2.5).** Add examples → Version 3+!

---

## 📊 Measuring Accuracy

### **Step 1: Create Test Set**

```bash
# Manually validate one complete document
python3 manage_cache.py list
# Take one cached file, manually review ALL 1,495 nodes
# Save as: backend/test_sets/AISC_validated.json
```

### **Step 2: Run Accuracy Test**

```python
# test_classifier_accuracy.py
import json
from app.pipeline.classifier import AIClassifier
from app.models import CINode

# Load test set
with open('backend/test_sets/AISC_validated.json') as f:
    test_data = json.load(f)

classifier = AIClassifier()

correct = 0
total = len(test_data)

for example in test_data:
    # Create CINode from test data
    node = CINode(**example['node'])
    
    # Classify
    result = classifier.classify_batch([node])[0]
    
    # Compare with ground truth
    expected = example['correct_classification']
    if (result.target_element == expected['target_element'] and
        result.role == expected['role']):
        correct += 1
    else:
        print(f"WRONG: {node.node_id}")
        print(f"  Expected: {expected}")
        print(f"  Got: {result}")

accuracy = correct / total
print(f"\nAccuracy: {accuracy:.2%} ({correct}/{total})")
```

---

## 🔄 Learning Loop (Long-term Strategy)

```
┌──────────────────────────────────────────────────────────────┐
│                    Week 1: Initial Deploy                    │
│  - Use current prompt                                        │
│  - Expected: 85-90% accuracy                                 │
└──────────────────────────────────────────────────────────────┘
                          ↓
┌──────────────────────────────────────────────────────────────┐
│                  Week 2-4: Validation Phase                  │
│  - Manually review 3-5 complete documents                    │
│  - Flag all errors                                           │
│  - Build golden_examples dataset (100-200 examples)          │
└──────────────────────────────────────────────────────────────┘
                          ↓
┌──────────────────────────────────────────────────────────────┐
│              Week 5: Implement RAG/Few-Shot                  │
│  - Add GoldenExampleRetriever                                │
│  - Inject 3-5 similar examples per classification            │
│  - Re-test accuracy on test set                              │
│  - Expected: 92-95% accuracy                                 │
└──────────────────────────────────────────────────────────────┘
                          ↓
┌──────────────────────────────────────────────────────────────┐
│            Week 6+: Continuous Improvement                   │
│  - Add human validation UI                                   │
│  - Each correction → Golden dataset                          │
│  - Monitor confidence scores                                 │
│  - Periodic prompt refinement                                │
│  - Expected: 95-98% accuracy after 50+ validated docs        │
└──────────────────────────────────────────────────────────────┘
```

---

## 🎓 AI Learning Concepts (For Your Understanding)

### **1. Pre-training (What Anthropic Does)**
- Anthropic trained Claude on **billions of tokens** of text
- Took **months** and **millions of dollars**
- Learned general language, reasoning, knowledge
- **You don't do this!**

### **2. Fine-tuning (Expensive, Requires Custom Setup)**
- Take pre-trained model, train on YOUR specific data
- Requires:
  - 1,000+ labeled examples
  - Custom deployment (not API)
  - Compute resources ($$$)
  - Technical expertise
- **Possible but overkill for your project**

### **3. Few-Shot Learning (What You SHOULD Use)**
- Include 3-10 examples in each prompt
- Model "learns" the pattern from examples
- No training required!
- Works with API models
- **THIS IS PERFECT FOR YOU!**

### **4. RAG - Retrieval-Augmented Generation (Advanced)**
- Store validated examples in database
- Retrieve relevant examples for each query
- Inject into prompt dynamically
- **Best long-term solution**

### **5. Prompt Engineering (Continuous)**
- Refine instructions based on errors
- Add edge cases, clarifications
- Iterative improvement
- **Free and effective!**

---

## 🚦 Practical Roadmap for Your Project

### **Phase 1: NOW (This Week)**
1. ✅ Current system works (85-90% accuracy estimated)
2. ✅ Cache prevents re-running expensive classifications
3. ✅ Monitor for errors during testing

**Action:** Just use it! Collect data on where it fails.

---

### **Phase 2: Short-term (Next 2-4 Weeks)**
1. **Manually validate 2-3 complete documents**
   - Upload → Classify → Download XML v2
   - Review every element manually
   - Document errors in spreadsheet

2. **Create golden examples file**
   ```bash
   # Save validated correct classifications
   backend/golden_examples/validated_examples.json
   ```

3. **Add 5-10 examples to prompt**
   - Edit `backend/app/pipeline/classifier.py`
   - Add examples to `CLASSIFICATION_PROMPT`
   - Test again → Measure improvement

**Expected outcome:** 92-95% accuracy

---

### **Phase 3: Medium-term (1-2 Months)**
1. **Implement GoldenExampleRetriever** (RAG)
   - Install: `pip install sentence-transformers`
   - Create similarity search
   - Inject examples dynamically

2. **Build validation UI**
   - Frontend: Review classifications
   - Flag errors
   - Correct → Save to golden dataset

3. **Add confidence-based auto-review**
   - Low confidence → Human review
   - High confidence → Auto-approve

**Expected outcome:** 95-98% accuracy

---

### **Phase 4: Long-term (Ongoing)**
1. **Continuous improvement loop**
   - Every correction → Golden dataset
   - Periodic prompt refinement
   - Monitor accuracy metrics
   - A/B test prompt variations

2. **Consider fine-tuning** (if needed)
   - Only if >1000 validated examples
   - Only if accuracy still not enough
   - Requires custom model deployment

---

## 💡 Key Takeaways

### ✅ **What You CAN Do:**
1. **Few-shot learning** - Add examples to prompts (EASY, HIGH IMPACT)
2. **RAG** - Retrieve similar examples dynamically (MEDIUM, VERY HIGH IMPACT)
3. **Human-in-the-loop** - Validate + correct → Build dataset (ONGOING)
4. **Prompt engineering** - Refine instructions iteratively (EASY, MEDIUM IMPACT)
5. **Confidence thresholds** - Auto-flag uncertain classifications (EASY)

### ❌ **What You CANNOT Do:**
1. ~~Retrain base model~~ (owned by Anthropic)
2. ~~Make model "remember" between API calls~~ (stateless)
3. ~~Guarantee 100% accuracy~~ (impossible with any AI)

### 🎯 **Realistic Expectations:**
- **Current**: 85-90% accuracy (good!)
- **With examples**: 92-95% accuracy (great!)
- **With RAG**: 95-98% accuracy (excellent!)
- **100% accuracy**: **IMPOSSIBLE** (not even humans!)

### 💰 **Cost Consideration:**
- Adding examples to prompts: **FREE** (just more tokens)
- Few-shot learning: **FREE** (same API)
- RAG: **FREE** (retrieval is local, API calls same)
- Fine-tuning: **EXPENSIVE** ($$$, custom deployment)

---

## 📝 Next Steps for You

1. **Read this document carefully** - Understand the concepts
2. **Test current system** - See where it fails
3. **Start simple** - Add 5 examples to prompt first
4. **Measure impact** - Did accuracy improve?
5. **Build golden dataset** - Validate 2-3 complete documents
6. **Implement RAG** - If you want 95%+ accuracy

**Remember:** AI is a tool, not magic. It needs good prompts, examples, and human validation to work well. Your caching system already prevents wasting money on re-classification. Now focus on improving accuracy through examples and validation!

---

## 📚 Further Reading

- [Few-Shot Learning Explained](https://en.wikipedia.org/wiki/Few-shot_learning)
- [RAG (Retrieval-Augmented Generation)](https://arxiv.org/abs/2005.11401)
- [Prompt Engineering Guide](https://www.promptingguide.ai/)
- [Claude Prompt Engineering](https://docs.anthropic.com/claude/docs/prompt-engineering)

**Questions?** Review this doc. Experiment. Learn by doing! 🚀
