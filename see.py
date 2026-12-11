"""SEE: a place to live weighed on three sides, Social, Environmental and Economic.

The header introduces the three, and the area profile is laid out under them.
"""

# side -> (name, colour that white text reads on, what it covers here, its groups of measures)
SIDES = {
    "social": ("Social", "#6a4bd6", "Schools, childcare, health care, safety and commuting",
               ("daily", "people")),
    "environmental": ("Environmental", "#157a41", "Flood risk, nature, air, weather and energy",
                      ("nature", "climate", "energy")),
    "economic": ("Economic", "#1d5ea8", "Home prices, taxes, monthly cost and local jobs",
                 ("money", "homes")),
}


def side_of(domain: str) -> str:
    return next(key for key, (_, _, _, domains) in SIDES.items() if domain in domains)
