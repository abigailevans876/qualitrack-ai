# Contributing to QualiTrack-AI & CQ-ARP

Thank you for contributing to **QualiTrack-AI**. Please adhere to the project's engineering and clinical governance boundaries:

## Development and architectural guardrails

1. **Zero-PHI egress:** Never pass raw patient counts, medical record numbers, or free-text clinical notes into `RepairAgent` prompts or external model endpoints.
2. **Deterministic math:** Compliance-rate calculations (`0% <= rate <= 100%`) and formula pre-checks must run deterministically in Python, never be delegated to an LLM.
3. **Precise formula terminology:** Formula text is tokenized with `openpyxl.formula.Tokenizer`; cell references are extracted separately to build the dependency graph. Do not describe this as Python AST parsing.
4. **Human-in-the-loop authority:** Only `HITLController` may transition metrics to `Associate-Verified` or write to the `AuditLedger`.
5. **Synthetic data only:** Do not commit or use real patient information or protected health information (PHI).

## Submitting changes

1. Fork the repository and create a feature branch (`git checkout -b feature/your-feature`).
2. Add or update automated tests in `tests/test_qualitrack.py`.
3. Install dependencies with `python -m pip install -r requirements.txt`.
4. Run the test suite:

   ```bash
   python -m pytest -v
   ```

5. Keep documentation consistent with the implementation and the Solution Design Report.
