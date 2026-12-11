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

# The badge letters, drawn edge to edge in their squares: width, height and outline of a capital
# in Source Sans 3 at weight 800 (SIL Open Font License 1.1, as shipped with Streamlit).
LETTERS = {
    "S": (493, 675,
           "M244 675Q179 675 115 652Q52 629 0 580L84 476Q119 506 163 521Q207 537 247 537Q290 537 310 523Q330 508 330 483Q330 464 319 453Q308 442 288 433Q268 424 239 413L156 378Q122 364 92 339Q62 315 43 280Q25 245 25 198Q25 143 55 98Q86 54 139 27Q193 0 262 0Q321 0 377 21Q432 42 475 82L391 186Q359 162 326 150Q293 138 262 138Q228 138 207 151Q187 164 187 189Q187 206 199 218Q211 230 233 239Q256 248 284 260L365 292Q406 308 434 333Q463 357 478 391Q493 424 493 470Q493 524 464 571Q435 618 379 646Q323 675 244 675Z"),
    "E": (424, 651,
           "M0 651V0H414V134H160V250H377V384H160V517H424V651Z"),
}


def side_of(domain: str) -> str:
    return next(key for key, (_, _, _, domains) in SIDES.items() if domain in domains)
