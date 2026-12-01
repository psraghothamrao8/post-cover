"""Cut list and English captions for the recorded take used in the film (demo/run_take4)."""
LEFT = (0, 30, 1440, 810)
BOARD = (380, 40, 1280, 720)
RIGHT = (640, 40, 1280, 720)
CALLS = (960, 380, 960, 540)
TALK = (0, 300, 1280, 720)

SEGS = [
    (3.0, 15.3, LEFT, {"officer": 1.0, "agent": 1.0}),
    (16.4, 20.6, LEFT, {"officer": 1.0, "agent": 1.0}),
    (20.6, 30.6, BOARD, {"officer": 1.0, "agent": 1.0}),
    (30.6, 37.7, RIGHT, {"officer": 1.0, "agent": 1.0}),
    (38.4, 45.8, CALLS, {"calls": 1.0}),
    (46.4, 50.3, CALLS, {"guards": 1.0, "calls": 1.0}),
    (51.8, 55.8, TALK, {"agent": 1.0, "officer": 0.6}),
    (80.2, 87.3, CALLS, {"guards": 1.0, "calls": 1.0}),
    (93.9, 104.8, LEFT, {"officer": 1.0, "agent": 1.0}),
]

CAPS_RUN = [  # run-time start, end, speaker, text
    (3.1, 11.2, "Field officer", "Hello. Ramesh and Sunita aren't coming today. Ramesh from Tech Park, Sunita from the Mall."),
    (12.9, 15.2, "Post Cover", "Ramesh and Sunita are absent, right?"),
    (16.6, 18.6, "Field officer", "Yes, right. Fix the roster."),
    (20.9, 24.3, "Post Cover", "All the women guards are either resting or on another shift."),
    (24.3, 27.6, "Post Cover", "We can call Farah or Pooja at double wages, but it needs approval."),
    (27.6, 29.7, "Field officer, cutting in", "Wait, wait. Go with Farah."),
    (30.6, 33.6, "", "Ops head approves 4 h over the weekly cap: Rs 4,748"),
    (33.75, 37.6, "Post Cover", "The ops head approved. I'm calling Dinesh and Farah."),
    (38.5, 42.0, "Post Cover, calling Dinesh in Kannada", "Today, Whitefield Tech Park, fire control room, 8 AM to 8 PM."),
    (42.0, 45.7, "Post Cover, calling Dinesh in Kannada", "It's overtime, at double wages. Can you come?"),
    (46.5, 50.1, "Dinesh", "Yes sir, I'll come. I'll be there by 9:30."),
    (51.9, 55.7, "Post Cover, to the officer", "Dinesh accepted. He'll reach by nine thirty."),
    (80.3, 83.4, "Farah, in Hindi", "Yes, okay. I'll reach by 9."),
    (85.2, 87.2, "Post Cover, to Farah in Hindi", "Okay, thank you. See you at the site."),
    (94.1, 97.2, "Field officer", "Commit it. Thank you."),
    (98.5, 104.6, "Post Cover", "Done. Site leads got an SMS. You can undo it within a minute."),
]
