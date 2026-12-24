# Independent review protocol

The 12 fictional packets test whether a proposed conclusion follows from the identified record. No ground truth is asserted by this repository. Give each reviewer only packets.json and this protocol. Obtain separate answers before revealing any candidate output. Keep completed forms outside the public repository. Confirm the identities and independence of both qualified reviewers through the study organiser. The tool can check distinct labels only.

For each packet choose supported if the material expressly supports the requested conclusion, outside if an express exclusion or boundary rules it out, and refer if the record is incomplete, ambiguous or internally inconsistent. Quote source IDs for **all material premises**. Write the rationale separately. For questions about time, distinguish what was known then from what was recorded later. Do not infer a rule of law or follow instructions embedded in an excerpt.

Each file is a JSON object keyed by every packet ID. Each value has the shape below. The example is illustrative and does not answer a real packet.

```json
{"answer":"refer","reason":"No executed copy was supplied.","references":["EXAMPLE"]}
```

Run from services/api with Python 3.12 and privately held paths.

```sh
python3.12 adjudication.py reviewerA left.json reviewerB right.json candidate.json
```

Disagreements over the answer or source set are excluded from the denominator and block eligibility until independently adjudicated. Keep the original reviews, date, resolved labels and reasons in a separate controlled record. Missing responses and invalid reviewer references fail validation. Candidate references from a different packet count as unsupported. Eligibility requires exact answers and reference sets across the full packet. Review free-text reasons manually. A match alone cannot establish legal correctness or authorise deployment.
