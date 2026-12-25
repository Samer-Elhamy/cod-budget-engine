# Sealed causes (`causes_sealed.json`)

Diagnosis accuracy on **sealed** causes is evaluated separately from known causes in `causes_known.json`.

- Copy `causes_sealed.json.example` to `causes_sealed.json` for local runs (file is gitignored by default).
- A **supervisor outside the agent path** authors the real sealed set before freezing prompts.
- Do not commit production sealed parameters to the public repo.