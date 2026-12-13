# SRAC GitHub Dependency Evidence privacy policy

SRAC-Project publishes the SRAC GitHub Dependency Evidence App and local command-line exporter. Its project maintainers are Sudip Datta and Devashri Datta. This policy covers the exporter, its GitHub App integration, and related support inquiries.

## Repository evidence

The exporter requests metadata and commit context for the repository selected by the operator. Depending on the selected options and GitHub permissions, it also requests the repository's SPDX software bill of materials and Dependabot alert responses. These records can include repository and account identifiers, commit references, dependency identifiers, and vulnerability details. Optional files supplied by the operator can contain component observations and safety assertions with reviewer names or other identifiers.

The exporter uses these records to create an evidence package, describe source coverage, and verify file integrity. It writes the package to the path chosen by the operator. The operator controls who can access the package, what they share, and when they remove it. The command-line exporter does not send evidence packages to an SRAC-Project service.

## Authentication and GitHub processing

The exporter uses a repository access token or a short-lived GitHub App installation token to authenticate to GitHub. In App mode, the installation operator uses the App signing key to request a token. Keep keys and tokens separate from evidence packages. GitHub processes account, installation, and API activity according to its own privacy statement. [GitHub General Privacy Statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement)

## Marketplace plan events

When the Marketplace webhook is enabled, GitHub sends plan events to an SRAC-Project endpoint hosted on Cloudflare Workers. The endpoint verifies the GitHub signature and records the delivery ID, GitHub account ID, plan ID, event type, effective time, and receipt time. SRAC-Project uses those fields to track purchases, changes, and cancellations and to avoid processing duplicate deliveries. The application does not store raw webhook bodies, email addresses from webhook payloads, or repository evidence in the event database.

The event database is configured to delete records after 90 days during its daily cleanup. Cloudflare's point-in-time recovery can retain database history for up to 30 additional days. [Cloudflare storage documentation](https://developers.cloudflare.com/durable-objects/api/sqlite-storage-api/#point-in-time-recovery-pitr)

## Support and privacy requests

If you contact SRAC-Project, the project uses the contact details and information you provide to respond to your inquiry. For private privacy inquiries or requests about information held by the project, email [sudip.datta21@gmail.com](mailto:sudip.datta21@gmail.com). The project repository also accepts general support issues. Keep credentials, personal information, and private repository evidence out of public issues. [General support](https://github.com/SRAC-Project/srac-adapters/issues)
