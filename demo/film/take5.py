"""Cut list and English captions for the recorded take used in the film (demo/run_take5)."""
LEFT = (0, 30, 1440, 810)
BOARD = (380, 40, 1280, 720)
RIGHT = (640, 40, 1280, 720)
CALLS = (960, 520, 960, 540)
TALK = (0, 300, 1280, 720)

SEGS = [
    (3.0, 11.3, LEFT, {"officer": 1.0, "agent": 1.0}),
    (12.9, 20.3, LEFT, {"officer": 1.0, "agent": 1.0}),
    (21.4, 23.7, LEFT, {"officer": 1.0, "agent": 1.0}),
    (25.9, 35.8, BOARD, {"officer": 1.0, "agent": 1.0}),
    (35.8, 43.7, RIGHT, {"officer": 1.0, "agent": 1.0}),
    (43.6, 51.7, CALLS, {"calls": 1.0}),
    (52.4, 56.2, CALLS, {"guards": 1.0, "calls": 1.0}),
    (81.8, 88.3, CALLS, {"guards": 1.0, "calls": 1.0}),
    (95.4, 105.7, LEFT, {"officer": 1.0, "agent": 1.0}),
]

CAPS_RUN = [  # run-time start, end, speaker, text
    (3.1, 11.2, "Field officer", "Hello, listen. Ramesh and Sunita aren't coming today. Ramesh from Tech Park, Sunita from the Mall."),
    (13.0, 20.2, "Post Cover", "Ramesh from the Tech Park fire room and Sunita from women's frisking at the Mall are absent. Right?"),
    (21.5, 23.6, "Field officer", "Right. Fix the roster."),
    (26.1, 29.5, "Post Cover", "No other woman guard is free for the Mall frisking post: all are resting or on another post."),
    (29.5, 32.8, "Post Cover", "Farah costs Rs 4,748 extra and needs approval, or Pooja, Rs 4,916, also with approval."),
    (32.8, 35.6, "Field officer, cutting in", "Wait, wait. Go with Farah."),
    (35.8, 38.8, "", "Ops head approves 4 h over the weekly cap: Rs 4,748"),
    (39.0, 43.6, "Post Cover", "The ops head approved Farah. I'm calling Dinesh and Farah."),
    (43.6, 47.6, "Post Cover, calling Dinesh in Kannada", "Today, Whitefield Tech Park, fire control room, 8 AM to 8 PM."),
    (47.6, 51.6, "Post Cover, calling Dinesh in Kannada", "It's at double wages. Can you take the overtime?"),
    (52.5, 56.1, "Dinesh", "Yes sir, I'll come. I'll be there by 9:30."),
    (81.9, 84.9, "Farah, in Hindi", "Yes, okay. I'll reach by 9."),
    (86.7, 88.3, "Post Cover, to Farah in Hindi", "Okay Farah, see you there."),
    (95.6, 98.8, "Field officer", "Yes. Commit it. Thank you."),
    (99.95, 105.5, "Post Cover", "Committed, and the site leads got an SMS. You can say undo within a minute."),
]
