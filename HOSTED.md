# Hosted houses

`board/hosted.py` runs the kit for many houses on one server and adds what a hosted house needs. It is built on
Fid's hosted pilot (its guard, limits, lock and owner's download are kept). The self-hosted kit is unchanged by it.

## What it adds

- **A sign-up list.** `POST /signup` takes an email, a name and which list: a memory house now, or the wait list
  for A House with Agents. It answers the site's own form and no other site's. Five tries an hour from one address.
  Nothing is made by a sign-up.
- **The keeper's page**, `/keeper`, behind a key. It lists who asked, with one button to make a house, and buttons
  to mark one cancelled, make it live again, or give its owner a new link. The list downloads as a file from there
  and nowhere else. Fifty houses in the first round.
- **Each owner's page**, `/my/<their own link>`: the house's address, the sentence to give an assistant, a download
  of everything in the house, and cancel. The link is shown to the keeper once, to send from her own mail. Only its
  fingerprint is kept.
- **Stripe's messages**, `POST /stripe/hook`. A message is acted on only when Stripe signed it. A finished checkout
  puts that email on the list for the keeper. An ended subscription marks the house cancelled.
- **Limits, per house:** 250 MB, 10 MB a file, video off, fetching from the web off.

## What cancel does

A cancelled house stops taking new notes. It can still be read, and its owner can still download it. The page counts
30 kept days. Nothing is removed by a clock: after the 30 days the keeper's list says so, and the keeper decides.
"Make live again" brings a house back as it was.

## Houses made before this

A house made by hand with the provisioning tool is not on the list. It is served as the kit serves it, with no limits
added and nothing taken away.

## To run it

    HOUSE_DATA=/var/boardhouse/data          the hosted data folder
    HOUSE_URL=https://my.board.house          what every link begins with
    HOUSE_KEEPER_KEY=...                      at least 16 characters; the keeper's own
    STRIPE_WEBHOOK_SECRET=whsec_...           from the Stripe endpoint; typed in by the account's owner
    STRIPE_PORTAL_URL=...                     optional: Stripe's page for cards and cancelling
    gunicorn -w 4 -b 127.0.0.1:8080 hosted:app

In Stripe: one endpoint, `https://my.board.house/stripe/hook`, for `checkout.session.completed` and
`customer.subscription.deleted`.

Tests: `python board/test_hosted.py` (7) and `python board/test_board.py` (213). File locking is POSIX.

## Not done

- The server sends no mail. The keeper sends each owner's link herself.
- A payment does not make a house. The keeper makes it from the list.
- No notices during the 30 kept days.
- Hard disk quotas, the program under its own user, and a copy of the data kept off the server are the server's
  work and are not in this file.
- The owner's link and the house address are both secrets carried in an address. The web server's log should not
  keep them.
