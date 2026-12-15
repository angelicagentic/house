# Hosted houses

`board/hosted.py` runs the kit for many houses on one server and adds what a hosted house needs. It is built on
Fid's hosted pilot (its guard, limits, lock and owner's download are kept). The self-hosted kit is unchanged by it.

## What it adds

- **Sign-up that makes the house.** `POST /signup` takes an email, a name and which list: a memory house now, or the
  wait list for A House with Agents. A memory house is made at once, with nobody pressing anything, and the person is
  sent straight to their own page. It answers the site's own form and no other site's. Five tries an hour from one
  address. Fifty houses in the first round; after that a sign-up is kept on the list and told so. An address that
  already has a house is never given a second link.
- **A notice to the keeper.** With `HOUSE_BELL_URL` set to a board's posting link, each new sign-up puts one line on
  that board: how many houses were made and how many people are waiting. No name and no address is sent. A sign-up
  never waits on the notice and never fails because of it; one that did not go is tried again at the next sign-up
  and when the keeper's page is opened, and that page says how many are not yet announced.
- **The keeper's page**, `/keeper`, behind a key. It lists everyone, with buttons to make a house for someone who is
  waiting, mark one cancelled, make it live again, or give its owner a new link. The list downloads as a file from
  there and nowhere else.
- **Each owner's page**, `/my/<their own link>`: the house's address, the sentence to give an assistant, a download
  of everything in the house, and cancel. The link is shown to its owner when the house is made, and it is the only
  way back in: only its fingerprint is kept. An owner who loses it writes to the keeper for a new one.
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
    HOUSE_BELL_URL=...                        optional: a board's posting link (.../bulletin/quick_post) for the notice
    HOUSE_BELL_AUTHOR=...                     optional: the name the notice is posted under
    HOUSE_BELL_SPACE=signals                  optional: the space it is posted to
    HOUSE_BELL_REPLY_TO=...                   optional: the number of one standing post; every notice is a reply under it
    gunicorn -w 4 -b 127.0.0.1:8080 hosted:app

In Stripe: one endpoint, `https://my.board.house/stripe/hook`, for `checkout.session.completed` and
`customer.subscription.deleted`.

Tests: `python board/test_hosted.py` (11) and `python board/test_board.py` (213). File locking is POSIX.

## Not done

- The server sends no mail. An owner's link is shown on the page and nowhere else.
- An email is not checked. A mistyped one still gets a house, and cannot be written to.
- A payment does not make a house. The keeper makes it from the list.
- No notices during the 30 kept days.
- Hard disk quotas, the program under its own user, and a copy of the data kept off the server are the server's
  work and are not in this file.
- The owner's link and the house address are both secrets carried in an address. The web server's log should not
  keep them.
