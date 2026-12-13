"""Six anchor sets for purchase or sign-up intent. Position 0 is rating 1, position 4 is rating 5.

Short and generic on purpose (paper App. C.1): the lowest says unlikely, the middle
says unsure, the highest says would. Averaging over six wordings reduces wording bias.
"""

ANCHOR_SETS = [
    [
        "I definitely would not buy or sign up for this.",
        "I probably wouldn't buy or sign up for this.",
        "I'm not sure whether I'd buy or sign up for this.",
        "I'd probably buy or sign up for this.",
        "I'd definitely buy or sign up for this.",
    ],
    [
        "It's very unlikely that I'd go for this.",
        "It's rather unlikely that I'd go for this.",
        "I might or might not go for this.",
        "It's quite likely that I'd go for this.",
        "It's very likely that I'd go for this.",
    ],
    [
        "This is not for me at all.",
        "I have some doubts, so probably not.",
        "I'm on the fence about this.",
        "This looks good, I'd likely give it a try.",
        "I want this, I'd get it right away.",
    ],
    [
        "No chance I'd spend my money or time on this.",
        "I'm leaning towards no.",
        "I could go either way.",
        "I'm leaning towards yes.",
        "Yes, I'd do it without hesitation.",
    ],
    [
        "I'd skip this.",
        "I probably wouldn't bother with this.",
        "Maybe, but I'd need to know more first.",
        "I'd probably try it.",
        "I'd definitely try it.",
    ],
    [
        "I'm not interested in this.",
        "I'm only slightly interested in this.",
        "I'm somewhat interested in this.",
        "I'm quite interested and would likely sign up or buy.",
        "I'm very interested and would definitely sign up or buy.",
    ],
]
