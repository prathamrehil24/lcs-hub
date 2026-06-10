# Validation Flow Diagram

## Stage 6: Validation Pipeline

```
┌─────────────────────────────────────────────────────────────────────┐
│                         VALIDATION STAGE                             │
│                      (Stage 6 of Pipeline)                          │
└─────────────────────────────────┬───────────────────────────────────┘
                                  │
                    INPUT: XML v2.0 ElementTree
                                  │
                                  ▼
         ┌────────────────────────────────────────────┐
         │         INITIALIZATION                     │
         │                                            │
         │  • Load XSD schema (icc-schema.xsd)       │
         │  • Load Schematron (bc-schematron.sch)    │
         │  • Initialize validators                  │
         └────────────────┬───────────────────────────┘
                          │
                          ▼
         ┌────────────────────────────────────────────┐
         │         STEP 1: XSD VALIDATION             │
         │      (Structural Compliance)               │
         │                                            │
         │  Schema: icc-schema.xsd v1.29.04          │
         │  Library: lxml.etree.XMLSchema            │
         │                                            │
         │  Validates:                                │
         │  ✓ Element presence                       │
         │  ✓ Element order                          │
         │  ✓ Attribute validity                     │
         │  ✓ Data types                             │
         │  ✓ Namespace correctness                  │
         └────────────────┬───────────────────────────┘
                          │
                          ▼
                    XSD Valid?
                          │
            ┌─────────────┴─────────────┐
            │                           │
         YES│                          │NO
            │                           │
            ▼                           ▼
    ┌──────────────┐          ┌─────────────────┐
    │  XSD PASS    │          │   XSD FAIL      │
    │              │          │                 │
    │ Continue to  │          │ • Collect errors│
    │ Schematron   │          │ • Log details   │
    └──────┬───────┘          │ • Stop or       │
           │                  │   continue      │
           │                  └────────┬────────┘
           │                           │
           │                           │
           └───────────┬───────────────┘
                       │
                       ▼
         ┌────────────────────────────────────────────┐
         │      STEP 2: SCHEMATRON VALIDATION         │
         │      (Business Rules Compliance)           │
         │                                            │
         │  Schema: bc-schematron.sch BC01.00.07     │
         │  Library: lxml.isoschematron              │
         │  Rules: 268+ business rules               │
         │                                            │
         │  Validates:                                │
         │  ✓ Complex relationships                  │
         │  ✓ Co-occurrence constraints              │
         │  ✓ Conditional rules                      │
         │  ✓ Cross-reference validity               │
         │  ✓ Context-dependent logic                │
         └────────────────┬───────────────────────────┘
                          │
                          ▼
                 Schematron Valid?
                          │
            ┌─────────────┴─────────────┐
            │                           │
         YES│                          │NO
            │                           │
            ▼                           ▼
    ┌──────────────┐          ┌─────────────────────┐
    │ SCHEMATRON   │          │  SCHEMATRON FAIL    │
    │    PASS      │          │                     │
    │              │          │ • Collect errors    │
    │ All rules    │          │ • Collect warnings  │
    │ satisfied    │          │ • Parse report      │
    └──────┬───────┘          │ • Log details       │
           │                  └──────────┬──────────┘
           │                             │
           │                             │
           └──────────┬──────────────────┘
                      │
                      ▼
         ┌────────────────────────────────────────────┐
         │      STEP 3: REPORT GENERATION             │
         │                                            │
         │  Create ValidationReport:                 │
         │  • Overall status (valid/invalid)         │
         │  • XSD results (errors list)              │
         │  • Schematron results (errors/warnings)   │
         │  • Total error count                      │
         │  • Total warning count                    │
         │  • Timestamp                              │
         │  • Statistics                             │
         └────────────────┬───────────────────────────┘
                          │
                          ▼
         ┌────────────────────────────────────────────┐
         │         STEP 4: ERROR ANALYSIS             │
         │                                            │
         │  For each error:                          │
         │  • Extract severity (error/warning)       │
         │  • Extract line number                    │
         │  • Extract XPath location                 │
         │  • Extract rule ID (Schematron)           │
         │  • Format message                         │
         └────────────────┬───────────────────────────┘
                          │
                          ▼
         ┌────────────────────────────────────────────┐
         │         STEP 5: LOGGING & STATS            │
         │                                            │
         │  Update statistics:                       │
         │  • Total validations performed            │
         │  • XSD validations run                    │
         │  • Schematron validations run             │
         │  • Valid documents count                  │
         │  • Invalid documents count                │
         │                                            │
         │  Log results:                             │
         │  • Log level based on severity            │
         │  • Include error details                  │
         │  • Include performance metrics            │
         └────────────────┬───────────────────────────┘
                          │
                          ▼
                   ┌──────────────┐
                   │ RETURN       │
                   │ Validation   │
                   │ Report       │
                   └──────┬───────┘
                          │
                          │
                          ▼
              OUTPUT: ValidationReport
              {
                valid: bool,
                xsd_validation: {...},
                schematron_validation: {...},
                total_errors: int,
                total_warnings: int,
                validated_at: timestamp
              }
```

---

## Error Flow Detail

```
┌─────────────────────────────────────────────────────────────┐
│                    XSD ERROR HANDLING                        │
└─────────────────────┬───────────────────────────────────────┘
                      │
                      ▼
            XML Parse Error?
                      │
         ┌────────────┴────────────┐
         │                         │
       YES│                       │NO
         │                         │
         ▼                         ▼
  ┌─────────────┐          ┌─────────────────┐
  │ XML Syntax  │          │ Run XSD         │
  │ Error       │          │ Validation      │
  │             │          └────────┬────────┘
  │ • Create    │                   │
  │   error     │                   ▼
  │ • Return    │          Schema violations?
  │   report    │                   │
  └─────────────┘         ┌─────────┴─────────┐
                          │                   │
                        YES│                 │NO
                          │                   │
                          ▼                   ▼
                  ┌──────────────┐    ┌─────────────┐
                  │ Parse        │    │ XSD         │
                  │ error_log    │    │ PASS        │
                  │              │    └─────────────┘
                  │ Extract:     │
                  │ • line       │
                  │ • column     │
                  │ • message    │
                  │ • path       │
                  └──────────────┘

┌─────────────────────────────────────────────────────────────┐
│                SCHEMATRON ERROR HANDLING                     │
└─────────────────────┬───────────────────────────────────────┘
                      │
                      ▼
              Run Schematron
                      │
                      ▼
           Store validation_report
                      │
                      ▼
              Parse SVRL report
                      │
         ┌────────────┴────────────┐
         │                         │
         ▼                         ▼
  ┌──────────────┐        ┌────────────────┐
  │ failed-      │        │ successful-    │
  │ assert       │        │ report         │
  │              │        │                │
  │ (ERRORS)     │        │ (WARNINGS)     │
  │              │        │                │
  │ Extract:     │        │ Extract:       │
  │ • rule_id    │        │ • rule_id      │
  │ • location   │        │ • location     │
  │ • test       │        │ • test         │
  │ • message    │        │ • message      │
  └──────────────┘        └────────────────┘
```

---

## Validation Decision Tree

```
                      Start Validation
                            │
                            ▼
                    Is XML well-formed?
                            │
              ┌─────────────┴─────────────┐
              │                           │
             NO│                         │YES
              │                           │
              ▼                           ▼
      ┌──────────────┐           Load into lxml tree
      │ FAIL         │                    │
      │ (Syntax)     │                    ▼
      └──────────────┘           Run XSD validation
                                          │
                              ┌───────────┴───────────┐
                              │                       │
                           FAIL│                     │PASS
                              │                       │
                              ▼                       ▼
                      ┌──────────────┐        Run Schematron
                      │ FAIL         │        validation
                      │ (XSD)        │                │
                      │              │    ┌───────────┴───────────┐
                      │ • Still run  │    │                       │
                      │   Schematron?│  FAIL│                    │PASS
                      └──────────────┘    │                       │
                                          ▼                       ▼
                                  ┌──────────────┐        ┌─────────────┐
                                  │ FAIL         │        │ PASS        │
                                  │ (Schematron) │        │             │
                                  │              │        │ • All rules │
                                  │ • Report     │        │   satisfied │
                                  │   errors     │        │ • Document  │
                                  │ • Report     │        │   valid     │
                                  │   warnings   │        └─────────────┘
                                  └──────────────┘
```

---

## Validation Report Flow

```
┌───────────────────────────────────────────────────────────────┐
│                   VALIDATION REPORT                           │
├───────────────────────────────────────────────────────────────┤
│                                                               │
│  ┌─────────────────────────────────────────────────────┐    │
│  │  XSD Validation Result                              │    │
│  ├─────────────────────────────────────────────────────┤    │
│  │  valid: bool                                        │    │
│  │  schema_version: "1.29.04"                          │    │
│  │  errors: [                                          │    │
│  │    {                                                │    │
│  │      severity: "error"                              │    │
│  │      validation_type: "xsd"                         │    │
│  │      message: "Error description"                   │    │
│  │      line: 42                                       │    │
│  │      column: 15                                     │    │
│  │      xpath: "/publication/volume[1]"                │    │
│  │    }                                                │    │
│  │  ]                                                  │    │
│  └─────────────────────────────────────────────────────┘    │
│                                                               │
│  ┌─────────────────────────────────────────────────────┐    │
│  │  Schematron Validation Result                       │    │
│  ├─────────────────────────────────────────────────────┤    │
│  │  valid: bool                                        │    │
│  │  schematron_version: "BC01.00.07"                   │    │
│  │  total_rules_checked: 268                           │    │
│  │  rules_passed: 266                                  │    │
│  │  rules_failed: 2                                    │    │
│  │  errors: [...]                                      │    │
│  │  warnings: [...]                                    │    │
│  └─────────────────────────────────────────────────────┘    │
│                                                               │
│  ┌─────────────────────────────────────────────────────┐    │
│  │  Summary                                            │    │
│  ├─────────────────────────────────────────────────────┤    │
│  │  valid: bool (overall)                              │    │
│  │  total_errors: int                                  │    │
│  │  total_warnings: int                                │    │
│  │  validated_at: "2026-05-15T10:30:00Z"               │    │
│  └─────────────────────────────────────────────────────┘    │
│                                                               │
└───────────────────────────────────────────────────────────────┘
```

---

## Performance Considerations

```
┌─────────────────────────────────────────────────────────────┐
│                   VALIDATION PERFORMANCE                     │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  Typical Processing Times (500KB XML):                      │
│                                                              │
│  ┌──────────────────────────────────────────────┐          │
│  │ XML Parsing                    ~1 second     │          │
│  └──────────────────────────────────────────────┘          │
│                                                              │
│  ┌──────────────────────────────────────────────┐          │
│  │ XSD Validation                 ~2 seconds    │          │
│  └──────────────────────────────────────────────┘          │
│                                                              │
│  ┌──────────────────────────────────────────────┐          │
│  │ Schematron Validation          ~5 seconds    │          │
│  │ (268+ rules)                                 │          │
│  └──────────────────────────────────────────────┘          │
│                                                              │
│  ┌──────────────────────────────────────────────┐          │
│  │ Report Generation              <1 second     │          │
│  └──────────────────────────────────────────────┘          │
│                                                              │
│  TOTAL: ~8-10 seconds                                       │
│                                                              │
│  ┌──────────────────────────────────────────────┐          │
│  │ Optimization Techniques:                     │          │
│  │  • Cache loaded schemas                      │          │
│  │  • Reuse validator instances                 │          │
│  │  • Skip Schematron for intermediate stages   │          │
│  │  • Run validations async for batch processing│          │
│  └──────────────────────────────────────────────┘          │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

---

## Integration with Conversion Pipeline

```
┌─────────────────────────────────────────────────────────────┐
│              FULL CONVERSION PIPELINE                        │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  Stage 1: PARSE              XML v1.0 → lxml tree           │
│                                                              │
│  Stage 2: NORMALIZE          lxml tree → CI tree            │
│                                                              │
│  Stage 3: CLASSIFY (AI)      CI tree → classified CI tree   │
│                                                              │
│  Stage 4: TRANSFORM          CI tree → XML v2.0 tree        │
│           ┌────────────────────────────────────────┐        │
│           │ Optional: Quick XSD validation         │        │
│           │ (catch major errors early)             │        │
│           └────────────────────────────────────────┘        │
│                                                              │
│  Stage 5: ENRICH (AI)        XML v2.0 → enhanced XML v2.0   │
│           ┌────────────────────────────────────────┐        │
│           │ Optional: XSD validation               │        │
│           └────────────────────────────────────────┘        │
│                                                              │
│  Stage 6: VALIDATE           XML v2.0 → Validation Report   │
│           ┌────────────────────────────────────────┐        │
│           │ ✓ XSD validation (REQUIRED)            │        │
│           │ ✓ Schematron validation (REQUIRED)     │        │
│           │ ✓ Generate complete report             │        │
│           └────────────────────────────────────────┘        │
│                                                              │
│  OUTPUT:  • XML v2.0 file                                   │
│           • Images/ folder                                  │
│           • ValidationReport object                         │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

---

**For detailed implementation, see:**
- [XSD_SCHEMATRON_VALIDATION_GUIDE.md](XSD_SCHEMATRON_VALIDATION_GUIDE.md)
- [VALIDATION_QUICK_REFERENCE.md](VALIDATION_QUICK_REFERENCE.md)
- [../backend/app/pipeline/validator.py](../backend/app/pipeline/validator.py)
