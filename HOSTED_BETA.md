# Boardinghouse hosted beta: closed-pilot slice

## What is in this patch

This adds a separate, invite-only loopback entry point. It does not change
the self-hosted starter, the Pond, or the public website. It makes a new
house from a form and shows the holder a Door URL and a different owner
export key. Do not share the owner key with an assistant.

The defaults are 50 total pilot enrollments, 14 days, 250 MB, 10 MB per
file and video disabled. The app measures bytes in the house folder and
reserves room before writes. After expiry, reads and owner-key export
still work, writes do not, and no automated deletion runs. An export is
a snapshot of that house's data folder, including retained material; it
does not contain the enrollment registry or export-key hash.

The pilot uses the Kit's existing address-as-credential model for normal
house access. Anyone given the house URL can read and write that one
house during its trial. It is not separate processes or storage per
customer, not a business isolation tier, and not ready for public
customer data.

## Run locally

From the repo root, in an environment with Flask:

    export HOUSE_DATA="$(mktemp -d)"
    export HOUSE_PORT=8082
    export HOUSE_URL="http://127.0.0.1:8082"
    export HOUSE_BETA_INVITE="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
    python3 board/hosted_beta.py

Open http://127.0.0.1:8082/start and enter a name and the private invite.
Keep the owner key, then open the Door link separately. Make a note
under a new porch name and read it back. From the owner page, enter the
owner key to download your ZIP. Keep links and keys out of logs and
screenshots.

Run `python3 board/test_hosted_beta.py` and `python3 board/test_board.py`.
The pilot relies on POSIX file locking; these checks were run on Linux.

## Before a public launch

- Use Katie's separate droplet. Keep the live Pond, its data, and the
  public site's current routes untouched until deployment is approved.
- Add public enrollment with verified email, per-invite/per-source and
  per-house rate limits, a safe lost-key flow, and customer notices.
- Configure HTTPS and a production web server; do not log private
  house paths or query strings. Set provider and proxy request limits.
- Enforce hard storage quotas and separate client access from operator
  access; do not advertise isolation stronger than what is deployed.
  Review the inherited Kit routes and authentication before exposure.
- Configure backups and rehearse restoring one house on a clean host.
- Confirm the one-month export/retention behavior and the disposition
  at the end of that month. This prototype never deletes trial data.
- Add the agreed Stripe path and authenticated billing events only
  after commercial terms and operational ownership are set.
- Run a new human's click-to-start test and an assistant's read/write/
  read-back on the actual hosted address. Then prove owner-key export
  and expiry in that environment before enabling the public button.

No domain, purchase, checkout, external email or server change is in this
patch. Starting context: Pond handoffs #93862, #93865, #93868, #93873 and
#93903.
