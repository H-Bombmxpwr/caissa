# Lessons with a coach

**Analysis → Lessons** is one board on two screens. You use Caissa, and your coach uses any browser. There is
nothing to install and no account to make. Talk on whatever call you like.

1. Choose **I am the student** or **I am the coach**.
2. Send the link. Anyone who has it can join, so send it only to the person it is for.
3. They open it within 45 minutes, type a name and choose **Join the lesson**.

Two people can also both use Caissa or both use a browser.

## On the board

- Moves show on both boards at once. A different move becomes a variation.
- Drag with the right button for an arrow, or right-click for a circle.
- The coach says who can move: **Both move**, **Only me** or **Only the student**.
- **Ask a question here** hides the moves that follow from the student until they find them or the coach shows
  them again. They are held back by the service, so they are not on the student's computer either.
- **Share from my library** opens a game of yours for both. Its moves and variations are sent. Your comments
  and evaluations are not.
- **Open from lichess** takes a game link, a public study link or a username.

## What is kept

Nothing. A lesson lives in the memory of the service while it runs. It is gone when whoever started it chooses
**End the lesson**, after two hours with nobody there, after twelve hours in any case, or if the service restarts. **Share from my library** is the only
way anything in your library reaches it. To keep a game you looked at together, save it from the analysis board.

## The service

Lessons go through `deploy/serve.py`, which also serves the download page. They need it to be online, unlike
the rest of Caissa. See `deploy/README.md` for running your own, and set its address in the **Lessons** page
under **Lesson service**.
