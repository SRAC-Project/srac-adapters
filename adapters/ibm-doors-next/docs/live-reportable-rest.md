# Live DOORS Next Reportable REST capture

This step retrieves bounded raw XML pages from a deployment-verified DOORS Next
Reportable REST request. It uses the community-maintained
[IBM ELM Python Client](https://github.com/IBM/ELM-Python-Client) for ELM
authentication and Reportable REST transport. That project explicitly states
that it is not an IBM-supported offering.

## Install and configure

```bash
python -m pip install -e ".[elm]"
```

Set credentials in environment variables; never put credentials in JSON,
command-line arguments, source control, or request URLs.

PowerShell:

```powershell
$env:ELM_USERNAME = "your-read-only-user"
$env:ELM_PASSWORD = "your-secret"
```

Copy live.example.json to a private local file. Set the ELM server origin,
deployment-verified Reportable REST request path and explicit selected
configuration URI. Keep page limits conservative.

Run:

```bash
doors-srac-fetch --config live.local.json --output-dir capture/
```

Use a fresh or empty output directory for each run. The output contains
`page-001.xml`, any subsequent pages, and `manifest.json`. The manifest records
each page's byte count and SHA-256 digest and whether capture stopped at the
page limit. Relative paging links are resolved against the current page and
cross-origin links are rejected.

## Next step

Use the configurable XML normalizer described in
[xml-normalization.md](xml-normalization.md). It requires explicit selectors
for the actual artifact record structure and configuration metadata. Raw
capture does not prove configuration membership by itself.

Reportable REST can be expensive on an ELM server. Coordinate with the ELM
administrator, scope queries narrowly, use a least-privilege read-only account,
and avoid frequent full-project exports. TLS verification is enabled by default.
