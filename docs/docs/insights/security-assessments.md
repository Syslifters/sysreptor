# Security Assessments

## AI-Pentest by syslifters.ai, December 2026

| | |
|---|---|
| **Tester** | Syslifters (in-house) with [syslifters.ai](https://syslifters.ai), AI-driven. |
| **Report date** | Dec 10, 2026 |
| **Tested version** | SysReptor pre-release 2026.105 (SysReptor Cloud test instance) |
| **Fixed in** | [v2026.113](https://github.com/Syslifters/sysreptor/releases/tag/2026.113) |
| **Findings** | 1 Critical · 7 High · 35 Medium · 7 Low (50 in total) |
| **Status** | 18 fixed · 3 partially fixed · 29 accepted |
| **Advisories** | [GitHub Security Advisories](https://github.com/Syslifters/sysreptor/security/advisories) (10 advisories, linked in the report) |

The test was done after a large refactor of the permission system. Some findings existed only in pre-release versions and never reached a production release.
We published security advisories and requested CVE numbers for every finding that is a vulnerability.
Accepted findings are design decisions, hardening suggestions or observations. The report explains why each one was accepted.

<div class="grid-reports grid-reports-single">
<figure>
    <a href="/assets/reports/SysReptor-AI-Pentest-Report.pdf" target="_blank" rel="noopener"><img alt="SysReptor AI-Pentest Report by syslifters.ai" src="/assets/reports/SysReptor-AI-Pentest-Report-Preview.png" /></a>
    <figcaption><a href="/assets/reports/SysReptor-AI-Pentest-Report.pdf" target="_blank" rel="noopener">Download full report</a> (PDF, 310 pages, 16 MB, written with SysReptor)</figcaption>
</figure>
</div>

::: info <DocBadge icon="mdi:robot" label="About syslifters.ai" />
syslifters.ai runs AI-driven penetration tests. Its AI agents act like real attackers.

[Learn more about syslifters.ai](https://syslifters.ai)
:::

::: info <DocBadge icon="mdi:shield-alert" label="Report a security issue" />

Discovered a security vulnerability?  
Report it responsibly through our vulnerability disclosure process.

[Disclose responsibly](https://github.com/Syslifters/sysreptor/security)

:::
