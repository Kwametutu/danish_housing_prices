"""SEE: a place to live weighed on three sides, Social, Environmental and Economic.

The header introduces the three, and the area profile is laid out under them.
"""

from i18n import mark

# side -> (name, colour that white text reads on, what it covers here, its groups of measures)
SIDES = {
    "social": (mark("Social"), "#6a4bd6", mark("Schools, day care, health care, safety and commuting"),
               ("daily", "people")),
    "environmental": (mark("Environmental"), "#157a41", mark("Flood risk, nature, air, weather and energy"),
                      ("nature", "climate", "energy")),
    "economic": (mark("Economic"), "#1d5ea8", mark("Home prices, taxes, monthly cost and local jobs"),
                 ("money", "homes")),
}

# The badge letters: width, height and outline of a capital in Source Serif 4 at weight 600 and
# optical size 60 (SIL Open Font License 1.1, as shipped with Streamlit). The badge fills its
# coloured block with the outline, whose aspect is close to the block's.
LETTERS = {
    "S": (401, 696,
           "M179 696Q127 696 81 682Q36 667 0 644L8 491H27L77 668L31 641L30 627Q57 644 79 654Q101 664 124 669Q148 673 176 673Q216 673 247 658Q279 643 297 613Q315 582 315 535Q315 498 299 472Q282 447 255 428Q227 409 195 394L162 378Q125 358 90 334Q55 310 33 274Q11 238 11 183Q11 127 37 86Q63 45 110 22Q157 0 218 0Q267 0 305 13Q344 26 371 48L367 195H349L296 26L345 46L348 73Q316 42 286 33Q256 23 221 23Q185 23 156 37Q126 50 108 78Q90 107 90 151Q90 187 107 212Q124 238 152 256Q179 275 211 291L244 308Q283 327 319 351Q355 375 378 411Q401 447 401 503Q401 560 376 604Q352 648 302 672Q253 696 179 696Z"),
    "E": (467, 664,
           "M0 664V645L104 632H152V664ZM73 664Q75 624 76 571Q77 518 77 461Q77 403 77 351V307Q77 255 77 199Q77 144 76 92Q75 40 73 0H185Q183 40 182 92Q181 144 181 200Q180 255 180 307V351Q180 403 181 461Q181 518 182 571Q183 624 185 664ZM130 664V639H417L381 652L449 476H467L455 664ZM130 338V312H310V338ZM329 436 296 335V316L329 215H347V436ZM0 19V0H152V32H104ZM433 178 364 12 401 25H121V0H439L451 178Z"),
}


def side_of(domain: str) -> str:
    return next(key for key, (_, _, _, domains) in SIDES.items() if domain in domains)
