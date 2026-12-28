# PennyWise for family

PennyWise helps Claude explain your share portfolio: what you own, how spread out
it is, and how it has done. It works on your phone or computer.

**It never needs your broker password, PIN or OTP. Don't give those to anyone,
including Claude.**

## Set up once (5 minutes, easiest on a computer)

1. Sign in at [claude.ai](https://claude.ai) with your own account.
2. Open the [plugins page](https://claude.ai/customize/plugins) and choose
   **Add > Add marketplace**.
3. Enter `udit-amin/PennyWise`, then add the **PennyWise** plugin.

   *If you were sent a file called `pennywise-plugin.zip` instead, choose
   **Add > Upload plugin** and pick that file.*
4. Create a Project called "My portfolio". If you see a **Project coordinator** switch,
   turn it off, so that charts appear in your chat. Then paste in the text from
   [PROJECT_INSTRUCTIONS.md](PROJECT_INSTRUCTIONS.md). This tells Claude to use
   PennyWise in every chat there.

The plugin belongs to your Claude account, so it also works in the Claude app on
your phone.

## Each time you want an update

1. Get your holdings:
   - **Groww:** tap your profile, then **Reports > Holdings > Stocks - Holdings
     statement**, and download it.
   - **Kotak Neo or another broker:** take screenshots of your Portfolio page.
     Scroll so that every share is in one of them.
2. Start a chat in Claude, attach the file or screenshots and ask, for example:
   - *How is my portfolio doing?*
   - *Show my investments by sector as a chart.*
   - *Am I putting too much into one company?*
3. Check that the number of shares and the total invested match your broker app. If
   they don't, tell Claude what's different.

If Claude says it can't run code, turn on code execution in Claude's settings.

## Optional, on a computer: connect Groww and Kotak Neo directly

This saves downloading a statement, and adds stock research. Keep the Claude desktop app
open on that computer while you use it. Chats on your phone may be able to use it too,
if they are linked to that computer.

1. Open the file `pennywise.mcpb` you were sent and install it in Claude.
2. In a chat, say *Connect my Groww* or *Connect my Kotak Neo*. A page opens by itself.
   - **Groww:** sign in and press **Allow**.
   - **Kotak Neo:** in its phone app, go to **Profile > Web Login** and scan the code. The
     first time, Claude asks for your 5-character client code, shown under Profile.
3. Claude notices when you're done and carries on.

You sign in on the broker's own page; PennyWise never sees your password. Groww ends the
login at 6 AM each day, so you'll get a new link the next time. Groww's page also
mentions placing orders. PennyWise can't do that, but only use this on your own
computer.

## Optional: tax when you sell

Ask *What tax would I pay if I sold this?* Claude will ask for your order history. In
Groww, tap your profile, then **Reports > Transactions > Stocks - Order history**, choose
**from before your very first purchase** until today, download it and attach it to the chat.

## If Groww says "5 active sessions limit reached"

Groww allows 5 logins at a time. Try again after 6 AM, when logins expire,
or share a holdings statement instead.

## Something in the list isn't yours?

Say *Leave out the gilt funds, they aren't mine*. PennyWise remembers it in every chat.
Say *Bring back the gilt funds* to undo it.

## Good to know

- You can hide your name and account number before sharing a screenshot.
- What you share goes to Claude, under your own account. It isn't sent to PennyWise
  or to whoever sent you this guide.
- PennyWise can't buy or sell anything.
- This is information, not investment advice. Check any figure that matters in your
  broker's app before you act on it.
