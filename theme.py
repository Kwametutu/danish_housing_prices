"""The look of the page: colours, the banner, cards and the "where it stands" strip.

Series colours are validated for colour-blind readers in both themes. Colour follows
the thing: blue is always the chosen area, orange the compared one, grey the country; a series that
is none of them takes violet or green, and the chosen area on a map is outlined in ink.
"""

import base64
import datetime as dt
import html
import math
import re
import textwrap
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import device
import i18n
import see
from i18n import mark, t

LIGHT = {"area": "#257de0", "other": "#f47230", "third": "#00b894", "grey": "#898781", "violet": "#6624a8",
         "ink": "#191919", "land": "#e9e8e4", "line": "#ffffff",
         "ramp": ["#dcebfb", "#a9ccf2", "#6fa8e8", "#3d84d8", "#2263b5", "#123f78"]}
DARK = {"area": "#338ced", "other": "#e76624", "third": "#00a888", "grey": "#9c9c9c", "violet": "#bd28a4",
        "ink": "#efefef", "land": "#33353b", "line": "#0e1117",
        "ramp": ["#1d3354", "#244a7c", "#2f68ab", "#468bd8", "#7db3ee", "#c3dcf8"]}
# One accent per subject, used on card edges and section headings.
# They are not the blue and orange of the chosen and the compared area.
ACCENTS = {"money": "#4a5fc1", "homes": "#0e93a8", "people": "#7a5ce6", "daily": "#b5446e",
           "nature": "#1f9d55", "energy": "#c28100", "climate": "#d6455d"}
# Names of Material Symbols, the line icons Streamlit ships. No emojis anywhere.
ICONS = {"money": "payments", "homes": "home_work", "people": "group", "daily": "commute",
         "nature": "park", "energy": "bolt", "climate": "partly_cloudy_day"}


LOGO = Path(__file__).resolve().parent / "assets" / "qidcas_partners_logo_white.svg"
# The Qidcas partners motto: the first letters spell the name.
MOTTO = ("Question", "Investigate", "Discover", "Communicate", "Act", "Sustain")


# The areas compared with the chosen one, in a fixed order: the colour, the line style and the name
# Streamlit's markdown gives the colour. The four colours (the chosen area's first) are separated for
# red-green and blue-yellow colour blindness in both modes (validate_palette, all pairs); the styles
# differ too, and from the chosen area's solid line and the dotted and dash-dotted grey ones.
COMPARED = (("other", "dash", "orange"), ("violet", "longdash", "violet"), ("third", "longdashdot", "green"))
MAX_COMPARED = len(COMPARED)


def compared(place: int) -> tuple[str, str, str]:
    """The colour (hex), line style and markdown colour name of the ``place``-th compared area."""
    key, dash, name = COMPARED[place]
    return colours()[key], dash, name


def colours() -> dict:
    try:
        dark = st.context.theme.type == "dark"
    except AttributeError:
        dark = False
    return DARK if dark else LIGHT


CSS = """<style>
[data-testid='stMainBlockContainer'] { max-width: 1200px; padding-top: .75rem; }
/* Figures line up in columns: every digit is as wide as the others. */
[data-testid='stMetricValue'], [data-testid='stMetricDelta'], .tile .value, .ptable td, .ends,
[data-testid='stMarkdownContainer'] td, .hero .chips span { font-variant-numeric: tabular-nums lining-nums; }
/* Headings in Inter at its display optical size: tighter and crisper as it grows. The tailed l keeps l, I and 1
   apart in names and figures. */
body, .stApp { font-optical-sizing: auto; font-feature-settings: 'cv05' 1; }
.hero h1, .section, .side span, [data-testid='stMarkdownContainer'] h4 {
  font-family: 'Inter', sans-serif !important; letter-spacing: -.018em; }
[data-testid='stMarkdownContainer'] h4 { font-weight: 650; }
/* Captions and notes in a quieter grey that still reads at 4.5:1. */
[data-testid='stCaptionContainer'], [data-testid='stCaptionContainer'] p { color: light-dark(#5b6676, #9aa6b8) !important; }
/* The page's own header band is the head of the page: Streamlit's empty strip above it only costs height. */
[data-testid='stHeader'] { display: none; }
.hero { background-color: #0f1b2a;
  background-image: linear-gradient(115deg, #0f1b2a 0%, #16406b 58%, #17624c 100%);
  color: #fff; border-radius: 16px; padding: 1.25rem 1.5rem 1.2rem; }
.hero .kicker { color: #8fd9b0; font-size: .78rem; font-weight: 700; letter-spacing: .09em;
  text-transform: uppercase; margin-bottom: .3rem; }
.hero h1 { color: #fff !important; font-size: 2.15rem !important; font-weight: 600 !important; line-height: 1.15;
  letter-spacing: -.015em; margin: 0; padding: 0; }
.hero p { color: #e4f0fa; margin: .35rem 0 0; font-size: .98rem; }
/* The three sides, S, E and E. */
.hero .sides { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: .6rem;
  margin-top: .85rem; }
/* Each card has a coloured portion the full height of the card, the letter inside it. */
.hero .sides > div { display: flex; align-items: stretch; border-radius: 12px; overflow: hidden;
  background: rgba(255,255,255,.1); border: 1px solid rgba(255,255,255,.2); }
.hero .sides b { position: relative; flex: none; aspect-ratio: 0.72; background: var(--side); }
/* The block is as tall as its row and 0.72 as wide; the letter, with its margin, fills it. */
.hero .sides b svg, .side b svg { position: absolute; inset: 0; width: 100%; height: 100%; fill: #fff; }
.hero .sides b svg.fit, .side b svg.fit { display: none; }
.hero .sides span { padding: .7rem .85rem; align-self: center; }
.hero .sides strong { display: block; font-size: .95rem; color: #fff; }
.hero .sides small { display: block; font-size: .78rem; line-height: 1.35; color: #dbe8f5; }
.side { display: flex; align-items: stretch; gap: .8rem; margin: 1.5rem 0 0; font-size: 1.35rem;
  font-weight: 750; border-bottom: 3px solid var(--side); }
.side b { position: relative; flex: none; aspect-ratio: 0.72; min-height: 3.6rem; background: var(--side);
  border-radius: 10px 10px 0 0; }
.side span { align-self: center; padding: .4rem 0; }
.hero .chips { display: flex; flex-wrap: wrap; gap: .45rem; margin-top: .75rem; }
.hero .chips span { background: rgba(255,255,255,.12); border: 1px solid rgba(255,255,255,.22);
  border-radius: 999px; padding: .12rem .7rem; font-size: .78rem; color: #fff; }
/* The slim band of every page after the first: letters, name and reach on one line. */
.hero.compact { display: flex; align-items: center; flex-wrap: wrap; gap: .4rem .9rem; padding: .55rem 1rem; }
.hero.compact .mini { display: flex; flex-wrap: wrap; gap: .3rem .9rem; flex: 0 1 auto; }
.hero.compact .mini span { display: inline-flex; align-items: center; gap: .35rem; color: #fff; font-size: .85rem;
  font-weight: 600; }
.hero.compact .mini b { position: relative; width: 1.35rem; height: 1.9rem; border-radius: 5px; background: var(--side); }
.hero.compact .mini b svg { position: absolute; inset: 0; width: 100%; height: 100%; fill: #fff; }
.hero.compact .mini b svg.fit { display: none; }
.hero.compact .name { font-size: 1.05rem; color: #fff; flex: 1 1 auto; }
.hero.compact .chips { margin-top: 0; flex: 0 1 auto; max-width: 100%; }  /* wraps rather than widen the page (Danish at 768 px) */
.hero.compact .chips span { font-size: .72rem; padding: .05rem .55rem; }
/* The menu, top row: four sections as tabs on one line, the open one underlined. */
.st-key-section, .st-key-section [data-testid='stButtonGroup'] { width: 100% !important; }
.st-key-section [data-testid='stButtonGroup'] > div { display: grid !important; gap: 0;
  width: 100% !important; max-width: none !important; grid-template-columns: repeat(5, minmax(0, 1fr));
  border-bottom: 1px solid rgba(128,128,128,.35); }
.st-key-section [data-testid='stButtonGroup'] button { width: 100%; justify-content: center;
  margin: 0 !important; border: 0 !important; border-radius: 0 !important; min-height: 3rem;
  background: transparent !important; padding: .5rem .2rem; }
.st-key-section [data-testid='stButtonGroup'] button * { font-size: .98rem; color: inherit; }
.st-key-section button[aria-checked='true'] { box-shadow: inset 0 -3px 0 #257de0;
  background: linear-gradient(180deg, rgba(37,125,224,0), rgba(37,125,224,.12)) !important; }
.st-key-section button[aria-checked='true'] * { font-weight: 700; }
/* Second row: the open section's pages, as small pills. */
.st-key-view [data-testid='stButtonGroup'] > div { display: flex !important; flex-wrap: wrap;
  gap: .45rem; }
.st-key-view [data-testid='stButtonGroup'] button { margin: 0 !important; min-height: 2.15rem;
  border-radius: 8px !important; border: 1px solid light-dark(#d5dbe4, #364156) !important;
  padding: .2rem .95rem; background: light-dark(#ffffff, #151c28) !important; }
.st-key-view [data-testid='stButtonGroup'] button * { font-size: .88rem; font-weight: 500; }
.st-key-view button[aria-checked='true'] { background: #1d5ea8 !important;
  border-color: #1d5ea8 !important; box-shadow: 0 2px 6px -2px rgba(29,94,168,.55); }
.st-key-view button[aria-checked='true'] * { color: #fff !important; font-weight: 600; }
/* The foot of every page. */
.foot { background: #0f1b2a; color: #c9d3de; border-radius: 16px; padding: 1.5rem 1.6rem 1.2rem;
  margin-top: 1.4rem; border-top: 4px solid #2e8b57; }
.foot .columns { display: grid; grid-template-columns: 1.15fr 1fr 1.35fr; gap: 1.8rem; }
.foot img { width: 165px; height: auto; display: block; margin: -.3rem 0 .6rem -.6rem; }
.foot p { color: #c9d3de; font-size: .82rem; line-height: 1.55; margin: 0 0 .5rem; }
.foot .head { color: #fff; font-weight: 700; font-size: .78rem; letter-spacing: .08em;
  text-transform: uppercase; margin-bottom: .5rem; }
/* The motto in two rows of three, as it is said. */
.foot .motto { display: grid; grid-template-columns: repeat(3, max-content); gap: .15rem 1rem; }
.foot .motto b { color: #4fb37e; }
.foot a { color: #8fd9b0 !important; text-decoration: underline; }
.section { display: flex; align-items: center; gap: .6rem; margin: 2rem 0 .25rem;
  font-size: 1.32rem; font-weight: 600; letter-spacing: -.01em; line-height: 1.25;
  border-left: 4px solid var(--accent); padding-left: .7rem; }
.section .icon { font-family: 'Material Symbols Rounded'; font-weight: 400; font-size: 1.35rem;
  line-height: 1; color: var(--accent); white-space: nowrap; flex: none; }
/* A row of cards shares one height; two by two on a phone. */
[class*='st-key-cards'] { display: grid !important; gap: .75rem;
  grid-template-columns: repeat(4, minmax(0, 1fr)); }
[class*='st-key-cards'] > div { width: 100% !important; height: 100%; }
[class*='st-key-cards'] [data-testid='stMetric'] { height: 100%; border-top: 3px solid #8d99ae !important; }
/* A card: white on the page, a hairline border and a soft shadow, the label quiet and the figure large. */
[data-testid='stMetric'] { background: light-dark(#ffffff, #151c28) !important;
  border: 1px solid light-dark(#e3e7ee, #2a3446) !important; border-radius: 12px !important;
  box-shadow: 0 1px 2px rgba(15,23,42,.05), 0 6px 16px -8px rgba(15,23,42,.10); padding: 0 !important; }
[data-testid='stMetric'] > div { padding: .85rem 1rem .8rem !important; }
[data-testid='stMetricLabel'] p { font-size: .84rem !important; font-weight: 600; letter-spacing: .005em;
  color: light-dark(#4a5568, #aab4c3) !important; }
/* A card's words wrap; nothing is cut off with an ellipsis. */
[data-testid='stMetricLabel'], [data-testid='stMetricLabel'] *,
[data-testid='stMetricValue'], [data-testid='stMetricValue'] *,
[data-testid='stMetricDelta'], [data-testid='stMetricDelta'] * {
  white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }
[data-testid='stMetricValue'] { font-size: 1.9rem; font-weight: 700; letter-spacing: -.015em; line-height: 1.25; }
.tiles { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .75rem; margin: .5rem 0; }
.tile { border: 1px solid light-dark(#e3e7ee, #2a3446); border-radius: 12px; padding: .8rem .95rem .7rem;
  border-top: 3px solid var(--accent); background: light-dark(#ffffff, #151c28);
  box-shadow: 0 1px 2px rgba(15,23,42,.05), 0 6px 16px -8px rgba(15,23,42,.10); }
.tile .name { font-size: .86rem; font-weight: 600; color: light-dark(#4a5568, #aab4c3); }
.tile .value { font-size: 1.7rem; font-weight: 700; letter-spacing: -.015em; line-height: 1.25; }
.tile .unit { font-size: .8rem; font-weight: 400; opacity: .75; margin-left: .3rem; }
.tile .unit.tight { margin-left: .05rem; }
.tile .note { font-size: .78rem; opacity: .75; margin-top: .15rem; }
.spark { position: relative; height: 26px; margin: .45rem 5px .1rem 0; }
.spark svg { width: 100%; height: 100%; display: block; overflow: visible; }
.spark b { position: absolute; width: 9px; height: 9px; border-radius: 50%; transform: translate(-50%, -50%);
  border: 2px solid var(--background-color, #fff); box-sizing: content-box; }
.strip { position: relative; height: 22px; margin: .45rem 0 .1rem; }
.strip .track { position: absolute; left: 0; right: 0; top: 10px; height: 3px; border-radius: 2px;
  background: rgba(128,128,128,.28); }
.strip i { position: absolute; top: 7px; width: 2px; height: 9px; margin-left: -1px;
  background: rgba(128,128,128,.55); }
.strip b { position: absolute; top: 4px; width: 14px; height: 14px; margin-left: -7px; border-radius: 50%;
  box-shadow: 0 0 0 2px var(--background, #fff); }
.strip .dk { position: absolute; top: 2px; width: 3px; height: 19px; margin-left: -1.5px;
  background: currentColor; opacity: .8; }
.strip .md { position: absolute; top: 5px; width: 11px; height: 11px; margin-left: -5.5px;
  background: currentColor; opacity: .8; transform: rotate(45deg); }
.ends { display: flex; justify-content: space-between; font-size: .78rem; opacity: .65; }
/* A card's label and note wrap instead of ending in an ellipsis: longer words (Danish) must stay readable. */
[data-testid='stMetricLabel'] [data-testid='stMarkdownContainer'], [data-testid='stMetricLabel'] p,
[data-testid='stMetricDelta'], [data-testid='stMetricDelta'] * {
  white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0);
  white-space: nowrap; }
/* The map credit stays, small and see-through, so that it does not hide the lower right of a map. */
.maplibregl-ctrl-attrib { background: rgba(255,255,255,.45) !important; font-size: 9px !important;
  line-height: 1.2 !important; padding: 0 4px !important; border-radius: 3px 0 0 0 !important; margin: 0 !important; }
.maplibregl-ctrl-attrib a { font-size: 9px !important; }
.maplibregl-ctrl-attrib-button { display: none !important; }
.maplibregl-ctrl-attrib.maplibregl-compact .maplibregl-ctrl-attrib-inner { display: block !important; }
.key { display: flex; flex-wrap: wrap; gap: 1rem; font-size: .84rem; margin: .3rem 0; align-items: center; }
.key span::before { content: ''; display: inline-block; width: .75rem; height: .75rem;
  border-radius: 50%; margin-right: .35rem; background: var(--dot); vertical-align: -1px; }
.key span.bar::before { width: 3px; border-radius: 0; background: currentColor; }
.key span.mid::before { width: .6rem; height: .6rem; border-radius: 0; background: currentColor;
  transform: rotate(45deg); }
/* Four cards in a row need a wide screen; a tablet gets two. */
/* The chosen segment or pill (the language, a choice of reference, a topic) and a slider's value are text in the primary colour, 3.89:1 on the dark page;
   the primary colour stays as it is because white text on the chip needs it to be darker. */
button[data-variant][aria-checked='true'] p, button[data-variant='pills'][aria-pressed='true'] p,
[data-testid='stSliderThumbValue'] p {
  color: light-dark(#1c64b4, #7ab6ff) !important; }
/* ...but a chosen page pill is a white label on its blue pill, which the rule above would turn blue on blue. */
.st-key-view button[data-variant='segmented_control'][aria-checked='true'] p { color: #fff !important; }
/* The language switch sits inside the top right corner of the header band, small and text-only (a flag stands for a
   country, not a language, and English has no one flag). Its box takes no height, so the header keeps its place. */
.st-key-language { position: relative; z-index: 20; height: 0 !important; min-height: 0 !important; }
div:has(> .st-key-language) { margin-bottom: -1rem; }
.st-key-language [data-testid='stSegmentedControl'], .st-key-language > div { position: absolute; right: .7rem; top: .5rem; }
.st-key-language button[data-variant='segmented_control'] { min-height: 1.55rem !important; height: 1.55rem; padding: 0 .55rem;
  background: rgba(255,255,255,.12) !important; border-color: rgba(255,255,255,.3) !important; }
.st-key-language button[data-variant='segmented_control'] p { font-size: .72rem !important; font-weight: 700; letter-spacing: .04em;
  color: #e4f0fa !important; }
.st-key-language button[data-variant='segmented_control'][aria-checked='true'] { background: #fff !important; }
.st-key-language button[data-variant='segmented_control'][aria-checked='true'] p { color: #0f3d73 !important; }
.hero .kicker, .hero.compact .name { padding-right: 5.2rem; }
.hero.compact { padding-right: 5.6rem; }
@media (max-width: 900px) {
  .foot .columns { grid-template-columns: 1fr 1fr; }
  .foot .columns > div:first-child { grid-column: 1 / -1; }
  [class*='st-key-cards'] { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .6rem; }
}
@media (max-width: 640px) {
  /* On a phone each section's icon sits above its name, so all four stay on one line. */
  .st-key-section [data-testid='stButtonGroup'] button span[data-has-shortcut] { display: flex;
    flex-direction: column; align-items: center; gap: .1rem; }
  .st-key-section [data-testid='stButtonGroup'] button * { font-size: .8rem; white-space: nowrap;
    line-height: 1.25; margin: 0; }
  .st-key-section [data-testid='stIconMaterial'] { font-size: 1.25rem !important; }
  /* Five sections: three above two, so that the longest name still has room. */
  .st-key-section [data-testid='stButtonGroup'] > div { grid-template-columns: repeat(6, minmax(0, 1fr)); }
  .st-key-section [data-testid='stButtonGroup'] > div > button:nth-child(-n+3) { grid-column: span 2; }
  .st-key-section [data-testid='stButtonGroup'] > div > button:nth-child(n+4) { grid-column: span 3; }
  .st-key-view [data-testid='stButtonGroup'] > div { gap: .35rem; }
  /* The pages of a section stand side by side and share the row; a long name wraps inside its pill. */
  .st-key-view, .st-key-view [data-testid='stButtonGroup'] { width: 100% !important; }
  .st-key-view [data-testid='stButtonGroup'] > div { width: 100% !important; max-width: none !important; }
  .st-key-view [data-testid='stButtonGroup'] button { padding: .15rem .6rem; flex: 1 1 8.5rem; }
  .st-key-view [data-testid='stButtonGroup'] button * { font-size: .8rem; white-space: normal !important; line-height: 1.2; }
  .foot { padding: 1.2rem 1rem 1rem; border-radius: 12px; }
  .foot .columns { grid-template-columns: 1fr; gap: 1.1rem; }
  [data-testid='stMainBlockContainer'] { padding-left: 1rem; padding-right: 1rem; }
  .hero { padding: .85rem 1rem; border-radius: 12px; }
  .hero.compact { padding: .5rem .8rem; gap: .3rem .6rem; }
  .hero.compact .name { font-size: .95rem; }
  /* On a phone each word sits under its letter, clear of the language switch in the corner. */
  .hero.compact .mini { flex: 1 1 100%; gap: .5rem; padding-right: 5.2rem; }
  .hero.compact .mini span { flex-direction: column; gap: .15rem; font-size: .7rem; }
  .hero.compact .chips { flex: 1 1 100%; gap: .3rem; }
  .hero.compact .chips span { font-size: .7rem; padding: .02rem .45rem; }
  .hero h1 { font-size: 1.3rem !important; }
  .hero p { font-size: .85rem; }
  /* A phone gets the three letters and names, so the figures start sooner. */
  .hero .sides { gap: .35rem; margin-top: .65rem; }
  .hero .sides > div { flex-direction: column; }
  /* On a phone the block is a band across the top: the letter stands as tall as the band. */
  .hero .sides b { width: 100%; height: 3.6rem; aspect-ratio: auto; }
  .hero .sides b svg.fill { display: none; }
  .hero .sides b svg.fit { display: block; left: 50%; width: auto; transform: translateX(-50%); inset: 0 auto 0 50%; height: 100%; }
  .hero .sides span { padding: .35rem .2rem .45rem; align-self: auto; }
  .hero .sides strong { font-size: .76rem; text-align: center; }
  .hero .sides small { display: none; }
  [class*='st-key-cards'] { gap: .5rem; }
  /* A card is padded once: padded twice, its label had 106 px and long words broke. */
  [data-testid='stMetric'] { padding: .5rem .55rem; }
  [data-testid='stMetric'] > div { padding-left: 0; padding-right: 0; }
  [data-testid='stMetricLabel'] p { font-size: .82rem; }
  [data-testid='stMetricValue'] { font-size: 1.3rem; }
  .tiles { grid-template-columns: 1fr; }
  [data-testid='stMarkdownContainer'] table { font-size: .8rem; width: 100%; }
  /* A column is never narrower than its longest word, so no word or figure is cut in two. */
  [data-testid='stMarkdownContainer'] :is(th, td) { padding: .25rem .3rem; overflow-wrap: break-word; }
}
/* At 320 px: one card to a row and smaller table text, so that long Danish words stay whole. */
@media (max-width: 340px) {
  [class*='st-key-cards'] { grid-template-columns: 1fr; }
}
/* The narrowest phones: the longest section name must still fit its tab. */
@media (max-width: 360px) {
  .st-key-section [data-testid='stButtonGroup'] button { padding-left: .15rem; padding-right: .15rem; }
  .st-key-section [data-testid='stButtonGroup'] button * { font-size: .72rem !important; }
  /* The three sides, one to a row: "Environmental" does not fit a third of the width at this size. */
  .hero .sides { grid-template-columns: 1fr; }
  .hero .sides > div { flex-direction: row; }
  .hero .sides b { width: 2.4rem; height: 2.6rem; flex: none; }
  .hero .sides span { text-align: left; align-self: center; padding: .3rem .6rem; }
  .hero .sides strong { text-align: left; }
}
/* A finger needs 44 px: every control is at least that high, and the small help marks reach it with padding that
   takes no room. */
/* The area box is wide enough for the longest name, "Lyngby-Taarbæk (Greater Copenhagen) · 173"; on a narrower
   screen the filters beside it wrap below it instead of cutting the name. A value that is still too long ends in an
   ellipsis, never a silent cut. */
[data-testid='stColumn']:has(.st-key-area) { min-width: min(100%, 23.5rem); }
[data-testid='stSelectbox'] input { text-overflow: ellipsis; }
@media (pointer: coarse), (max-width: 1024px) {
  [data-testid='stButtonGroup'] button, [data-testid^='stBaseButton'], [data-testid='stPopover'] button,
  [data-testid='stNumberInputStepDown'], [data-testid='stNumberInputStepUp'] { min-height: 44px; min-width: 44px; }
  .st-key-view [data-testid='stButtonGroup'] button { min-height: 44px; }
  [data-testid='stSelectbox'] [role='group'], [data-testid='stSelectbox'] input,
  [data-testid='stMultiSelect'] [role='group'], [data-testid='stMultiSelect'] input,
  [data-testid='stNumberInputField'], [data-testid='stNumberInputContainer'] { min-height: 44px; }
  [data-testid='stSelectbox'] button, [data-testid='stMultiSelect'] button { min-width: 44px; min-height: 44px; }
  /* A slider's handle is a 12 px dot (the only element of it that is positioned by its own style); a finger
     can take hold of it 16 px around, and of the track at 44 px. */
  [data-testid='stSlider'] [data-orientation='horizontal'] { min-height: 44px; }
  [data-testid='stSlider'] div[data-rac][style*='position: absolute']::after { content: ''; position: absolute;
    inset: -16px; }
  [data-testid='stRadioOption'], [data-testid='stCheckbox'] label { min-height: 44px; align-items: center;
    padding-right: .5rem; }
  /* Choices that wrap stand close: the 44 px targets already part them. */
  [data-testid='stRadio'] [role='radiogroup'] { row-gap: 0 !important; }
  [data-testid='stExpander'] summary { min-height: 44px; align-items: center; }
  /* The help icon's own target grows; a real button with help text keeps its size (Reset all choices stood 74 px tall in a
     46 px slot). */
  [data-testid='stTooltipHoverTarget'] button:not([data-testid^='stBaseButton']) { box-sizing: content-box; padding: 14px; margin: -14px; }
}
/* A table on a phone: wrapped headings and rows, a bar behind the figure, the chosen area shaded. */
.ptable { --bar: rgba(37,125,224,.22); margin: .3rem 0 .6rem; overflow-y: auto; overflow-x: hidden; }
.ptable table { width: 100%; table-layout: auto; border-collapse: collapse; font-size: .82rem; }
.ptable :is(th, td) { padding: .3rem .3rem; overflow-wrap: break-word; vertical-align: top;
  border-bottom: 1px solid rgba(128,128,128,.25); }
/* A grey that suits both themes: the pop-up of "More columns" is outside the page, where light-dark() cannot tell. */
.ptable th { background: rgba(128,128,128,.2); text-align: right;
  font-weight: 650; line-height: 1.2; }
.ptable td { text-align: right; font-variant-numeric: tabular-nums; }
.ptable :is(th, td):first-child { text-align: left; width: 34%; }
.ptable tr.area td { background-color: rgba(37,125,224,.16); font-weight: 650; }
.ptable tr.other td { background-color: rgba(244,114,48,.16); }
/* Every chosen area stays in view: the chips take as many lines as they need instead of scrolling out of sight. */
[data-testid='stMultiSelect'] [role='group'] { max-height: none !important; height: auto !important; }
[data-testid='stMultiSelectTagsContainer'] { flex-wrap: wrap !important; overflow: visible !important; gap: .3rem; }
[data-testid='stMultiSelectTagsContainer'] [data-tag] { max-width: 100% !important; height: auto !important; min-height: 1.75rem; }
[data-testid='stMultiSelectTagsContainer'] [data-tag] > span:first-child { max-width: none !important; height: auto !important;
  white-space: normal; line-height: 1.25; padding-top: .2rem; padding-bottom: .2rem; }
/* With the three areas chosen nothing more can be typed, so the empty search box takes no line of its own. */
[data-testid='stMultiSelectTagsContainer']:has([data-tag-index='2']) input { position: absolute; opacity: 0;
  width: 1px !important; min-width: 0 !important; }
/* The language switch is small to look at; a finger still gets 44 px. */
.st-key-language button { position: relative; }
.st-key-language button::after { content: ''; position: absolute; inset: -10px 0; }
/* Last, so that it wins over the table rules above: at 320 px the tables are set a size smaller. */
@media (max-width: 340px) {
  .ptable table, [data-testid='stMarkdownContainer'] table { font-size: .72rem; }
  .ptable :is(th, td), [data-testid='stMarkdownContainer'] :is(th, td) { padding: .2rem .18rem; }
}
</style>"""


def hero(title: str, subtitle: str, facts: tuple[str, ...], compact: bool = False) -> None:
    """The head of the page: what it is for, its three sides and how far its figures reach.

    ``compact`` is the slim band for every page after the first: the three letters as small
    blocks, each with the word it stands for, then the name and how far the figures reach, so
    the page's own figures start on the first screen.
    """
    # The letters spell SEE in every language: they are the English initials.
    sides = "".join(
        f'<div style="--side:{colour}"><b>{letter(name[0])}</b><span><strong>{t(name)}</strong>'
        f"<small>{html.escape(t(covers))}</small></span></div>"
        for name, colour, covers, _ in see.SIDES.values()
    )
    chips = "".join(f"<span>{html.escape(fact)}</span>" for fact in facts)
    if compact:
        blocks = "".join(f'<span><b style="--side:{colour}">{letter(name[0])}</b>{t(name)}</span>'
                         for name, colour, _, _ in see.SIDES.values())
        st.markdown(f'<div class="hero compact"><div class="mini">{blocks}</div>'
                    f'<strong class="name">{html.escape(title)}</strong><div class="chips">{chips}</div></div>',
                    unsafe_allow_html=True)
        return
    st.markdown(
        f'<div class="hero"><div class="kicker">{t("A triple-bottom-line view of Denmark's municipalities")}</div>'
        f"<h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p>"
        f'<div class="sides">{sides}</div><div class="chips">{chips}</div></div>',
        unsafe_allow_html=True,
    )


LETTER_MARGIN = 0.1  # of the letter's height, left clear on every side of it


def letter(char: str) -> str:
    """A capital drawn to fill its coloured block (``fill``), or to stand tall in a band (``fit``)."""
    width, height, outline = see.LETTERS[char]
    margin = round(height * LETTER_MARGIN)
    box = (f'viewBox="{-margin} {-margin} {width + 2 * margin} {height + 2 * margin}" '
           'aria-hidden="true"')
    return (f'<svg class="fill" {box} preserveAspectRatio="none"><path d="{outline}"/></svg>'
            f'<svg class="fit" {box}><path d="{outline}"/></svg>')


def side(key: str) -> None:
    """The heading over one of the three sides."""
    name, colour, _, _ = see.SIDES[key]
    st.markdown(
        f'<div class="side" id="{key}" role="heading" aria-level="2" style="--side:{colour}">'
        f"<b>{letter(name[0])}</b><span>{t(name)}</span></div>",
        unsafe_allow_html=True,
    )


def only(pages: tuple[str, ...], everything: list[str]) -> None:
    """Show the open section's pages in the second row of the menu, and hide the others."""
    hidden = ",".join(
        f".st-key-view [data-testid='stButtonGroup'] button:nth-of-type({place})"
        for place, page in enumerate(everything, 1) if page not in pages
    )
    st.html(f"<style>{hidden} {{ display: none !important; }}</style>")


def _links(text: str) -> str:
    """Escaped text whose markdown links are real links: inside the footer's HTML, markdown is not read."""
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" target="_blank">\1</a>', html.escape(text))


def footer(sources: str, sources_page: str) -> None:
    """The Qidcas partners logo and motto, what the page is, and where its figures come from."""
    logo = base64.b64encode(LOGO.read_bytes()).decode()
    language = "" if i18n.lang() == i18n.DEFAULT else f"&{i18n.KEY}={i18n.lang()}"
    motto = "".join(f"<span><b>{word[0]}</b>{word[1:]}</span>" for word in MOTTO)
    # One line: markdown would show indented HTML as code.
    st.markdown(
        '<div class="foot"><div class="columns">'
        f'<div><img alt="Qidcas partners" src="data:image/svg+xml;base64,{logo}">'
        f'<p class="motto">{motto}</p></div>'
        f'<div><div class="head">{t("About")}</div>'
        f'<p>{t("Free to use. The figures are official and update automatically when the publishers release new ones.")}'
        f'</p><p>{t("A guide for comparing places, not financial advice.")}</p></div>'
        f'<div><div class="head">{t("Data")}</div><p>{_links(sources)}</p>'
        f'<p><a href="?view={sources_page}{language}" target="_self">{t("Sources, method and terms")}</a></p></div>'
        "</div></div>",
        unsafe_allow_html=True,
    )


def section(title: str, domain: str = "money", icon: str = "") -> None:
    st.markdown(
        f'<div class="section" role="heading" aria-level="3" style="--accent:{ACCENTS[domain]}">'
        f'<span class="icon" aria-hidden="true">{icon or ICONS[domain]}</span>'
        f"<span>{html.escape(title)}</span></div>",
        unsafe_allow_html=True,
    )


# A map leaves this much room under it for its colour bar: numbered breaks, then the title.
# The bar's own height, its numbered breaks and the title: 39 px and 15 px a line of the title (see ``legend_bar``).
MAP_MARGIN = {"l": 8, "r": 8, "t": 16, "b": 100}  # room for the tips of Skagen and Bornholm; for a title of 4 lines
TITLE_CHARS = 36  # a line of the colour bar's title, 12 px type: about 230 px, which a 320 px screen holds


def scale_ends(values, steps: int = 4) -> tuple[float, float, list[float]]:
    """Rounded ends for a colour bar, the lowest just below and the highest just above the data.

    Returns ``(low, high, ticks)`` where the ticks run from ``low`` to ``high`` in equal, round
    steps, so both ends of the bar are labelled and every value falls between them.
    """
    values = [float(v) for v in values if v == v]
    low, high = min(values), max(values)
    if high <= low:
        high = low + 1
    raw = (high - low) / steps
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)
    start = math.floor(low / step) * step
    end = math.ceil(high / step) * step
    count = round((end - start) / step)
    return start, end, [round(start + i * step, 10) for i in range(count + 1)]


def legend_bar(title: str, suffix: str = "", values=None) -> dict:
    """A horizontal colour bar that sits clear below a map, with numbered breaks.

    Plotly draws the break numbers under the bar, so the map needs ``MAP_MARGIN`` or they are
    cut off, and the title goes under them so that it cannot cover the map. With ``values`` the bar
    starts and ends on round numbers that hold the lowest and the highest value, both labelled;
    the trace is given the same ends through ``zmin`` and ``zmax`` (see ``scale_range``).
    """
    bar = {"orientation": "h", "thickness": 12, "len": 0.85, "x": 0.5, "xanchor": "center",
           "y": 0, "yanchor": "top", "ypad": 8, "nticks": 6, "ticks": "outside", "ticklen": 4,
           "ticksuffix": i18n.localise("0" + suffix)[1:], "tickfont": {"size": 12},
           "title": {"text": "<br>".join(textwrap.wrap(title, TITLE_CHARS)), "side": "bottom", "font": {"size": 12}}}
    if values is not None and len(values):
        _, _, ticks = scale_ends(values)
        bar["tickmode"] = "array"
        bar["tickvals"] = ticks
        thousands = max(abs(v) for v in ticks) >= 10_000 or all(v == 0 or abs(v) >= 1000 for v in ticks)
        scaled = [v / 1000 for v in ticks] if thousands else ticks
        digits = next(d for d in range(4) if all(abs(round(v, d) - v) < 1e-9 for v in scaled) or d == 3)
        ending = bar.pop("ticksuffix")  # a labelled tick carries its own unit
        bar["ticktext"] = [("0" if v == 0 else i18n.number(v, digits) + ("k" if thousands else "")) + ending
                           for v in scaled]
    return bar


def scale_range(values) -> dict:
    """``zmin`` and ``zmax`` that match ``legend_bar``'s rounded ends."""
    low, high, _ = scale_ends(values)
    return {"zmin": low, "zmax": high}


def position(value: float, low: float, high: float) -> float:
    """Where ``value`` sits between ``low`` and ``high``, in per cent, kept on the track."""
    if high <= low:
        return 50.0
    return round(min(max((value - low) / (high - low), 0), 1) * 100, 2)


def strip(everyone: list[float], marks: list[tuple[float, str]], country: float | None,
          low_text: str, high_text: str, median: float | None = None) -> str:
    """Every municipality as a tick, the chosen ones as dots, the country as a bar, the middle one as a diamond."""
    low, high = min(everyone), max(everyone)
    ticks = "".join(f'<i style="left:{position(v, low, high)}%"></i>' for v in everyone)
    bar = "" if country is None else f'<span class="dk" style="left:{position(country, low, high)}%"></span>'
    bar += "" if median is None else f'<span class="md" style="left:{position(median, low, high)}%"></span>'
    dots = "".join(
        f'<b style="left:{position(v, low, high)}%;background:{colour}"></b>'
        for v, colour in reversed(marks)
    )
    return (
        f'<div class="strip"><div class="track"></div>{ticks}{bar}{dots}</div>'
        f'<div class="ends"><span>{low_text}</span><span>{high_text}</span></div>'
    )


def spark(years: list[int], values: list[float], colour: str, label: str) -> str:
    """A small line of a measure by year, the last year marked; gaps in the years are not joined."""
    low, high = min(values), max(values)
    # A swing under 6% of the level fills only part of the height: 25.5% flat is not a collapse.
    span = max(high - low, 0.06 * abs(sum(values) / len(values))) or 1.0
    middle = (high + low) / 2
    x = lambda year: (year - years[0]) / max(years[-1] - years[0], 1) * 100
    y = lambda v: 12 - (v - middle) / span * 20
    runs, run = [], []
    for k, (year, v) in enumerate(zip(years, values)):
        if run and year - years[k - 1] > 1:
            runs.append(run)
            run = []
        run.append(f"{x(year):.1f},{y(v):.1f}")
    runs.append(run)
    lines = "".join(
        f'<polyline points="{" ".join(r)}" fill="none" stroke="{colour}" stroke-width="2" '
        'stroke-linejoin="round" vector-effect="non-scaling-stroke"/>' for r in runs if len(r) > 1)
    end = f'<b style="left:{x(years[-1]):.1f}%;top:{y(values[-1]) / 24 * 100:.1f}%;background:{colour}"></b>'
    return (f'<div class="spark" role="img" aria-label="{label}">'
            f'<svg viewBox="0 0 100 24" preserveAspectRatio="none">{lines}</svg>{end}</div>')


MISSING = "—"  # what a table writes where a figure is not published (a phone's table writes the same)

# A desktop table is a canvas: it cannot wrap a word, so a column is as wide as its longest cell or it cuts the cell.
CHAR_PX = 7        # one character of the grid's 14 px type
CELL_PAD = 16      # the cell's own padding, and room for the sort arrow
HEAD_CHARS = 12    # a figure column's heading longer than this is cut with an ellipsis rather than widening it
TEXT_CHARS = 60    # likewise a text cell: a name wider than this ends in an ellipsis
LABEL_CHARS = 14   # a text column after the first (a section's name) is held to this, so the row's name keeps its room
GRID_BUDGET = 850  # the width a table has in the page on a 1024 px screen (864 px), less the grid's own scrollbar when it scrolls; wider screens leave a margin
BAR_PX = 90        # a column drawn as a bar needs no more than its heading
MEASURE_MIN = 200  # a row's name is never squeezed below this, whatever the other columns ask for
# The grid cannot wrap a cell in a row of the usual height, so a long name was cut at the column's edge
# ("Population change in five years, 9"). A row taller than 4rem lets the grid wrap: three lines of 14 px type.
WRAP_ROW = 66
WRAP_LINES = 3
WRAP_LABEL_CHARS = 10  # while the rows wrap, a section's name may go down to this and wrap too


def wrapped_lines(text: str, width: int) -> int:
    """Lines a cell of ``width`` pixels needs for ``text`` when the grid wraps it at spaces."""
    per = max(1, (width - CELL_PAD) // CHAR_PX)
    lines, used = 1, 0
    for word in str(text).split():
        if used and used + 1 + len(word) > per:
            lines, used = lines + 1, len(word)
        else:
            used += (1 if used else 0) + len(word)
    return lines


def needs_wrap(frame: pd.DataFrame, widths: dict[str, int]) -> bool:
    """Whether a text cell is wider than its column, so that one line would cut it."""
    texts = frame.select_dtypes(exclude="number").columns
    return any(column in widths and wrapped_lines(value, widths[column]) > 1
               for column in texts for value in frame[column].dropna())


def content_widths(frame: pd.DataFrame, formats: dict[str, str] | None = None, links: tuple[str, ...] = (),
                   bars: tuple[str, ...] = (), wrap: bool = False) -> dict[str, int]:
    """Pixels each column needs for its longest cell, so a table of many columns shows all of them.

    A figure is never cut: its column takes the width of its longest drawn figure and of its heading (a long
    heading counts for ``HEAD_CHARS`` and ends in an ellipsis). A text column is capped at ``TEXT_CHARS``;
    a bar column is ``BAR_PX`` wide. When the sum passes ``GRID_BUDGET`` the widest text columns give way, level with
    each other, the row's name (the first) down to ``MEASURE_MIN`` and the others down to ``LABEL_CHARS`` characters.
    With ``wrap`` the rows are tall enough for ``WRAP_LINES`` lines: the other text columns give way first, down to
    ``WRAP_LABEL_CHARS``, so that the row's name keeps the most room.
    """
    formats = formats or {}
    texts = list(frame.select_dtypes(exclude="number").columns)
    widths = {}
    for column in frame.columns:
        if column in bars:
            widths[column] = BAR_PX
            continue
        cells = [len(html.unescape(_phone_cell(v, column, formats, links))) for v in frame[column]]
        chars = min(max(cells, default=0), TEXT_CHARS) if column in texts else max(cells, default=0)
        head = min(len(str(column)), TEXT_CHARS if column in texts else HEAD_CHARS)
        widths[column] = max(chars, head) * CHAR_PX + CELL_PAD
    first = frame.columns[0]
    label = (WRAP_LABEL_CHARS if wrap else LABEL_CHARS) * CHAR_PX + CELL_PAD
    floors = {c: MEASURE_MIN if c == first else label for c in texts}
    # The widest text column gives up a pixel at a time, so that the long ones end up level with each other;
    # while the rows wrap, the row's name gives way only once the others are at their floor.
    while sum(widths.values()) > GRID_BUDGET:
        room = [c for c in texts if widths[c] > floors[c]]
        if wrap and any(c != first for c in room):
            room = [c for c in room if c != first]
        if not room:
            break
        widths[max(room, key=widths.get)] -= 1
    return widths


def table(frame: pd.DataFrame, formats: dict[str, str] | None = None, *, shade: dict[int, str] | None = None,
          bars: dict[str, tuple[float, float]] | None = None, height: int | None = None,
          select: tuple[str, object] | None = None, links: tuple[str, ...] = (), fit: bool = False):
    """A table whose headings stay put while it scrolls and sort the rows when clicked.

    Parameters
    ----------
    frame : DataFrame
        One row per line; numbers are kept as numbers so that a click sorts them as numbers.
    formats : dict, optional
        Column -> printf format (``"%.1f"``) for the number columns.
    shade : dict, optional
        Row position -> ``"area"`` or ``"other"``: the rows of the chosen and the compared areas.
    bars : dict, optional
        Column -> (low, high): drawn as a bar inside the cell, longest at ``high``.
    height : int, optional
        Pixels; a long table scrolls inside it with its heading fixed. Default: up to 18 rows.
    select : tuple, optional
        (widget key, callback): a click on a row calls the callback; the row is read from
        ``st.session_state[key]["selection"]["rows"]``, as positions in ``frame`` however it is sorted.
    links : tuple, optional
        Columns that hold addresses, drawn as a link reading "Open".
    fit : bool, optional
        Size every column to its contents instead of the fixed widths, for a table with many columns.
        A module that calls this must run with the ``theme`` of the same release (see reloads.py).
    """
    if device.phone():
        return phone_table(frame, formats, shade=shade, bars=bars, height=height, links=links)
    config, written = {}, {}
    # Five columns or more: each takes the width of its longest cell, so none is cut off at the edge.
    sized = content_widths(frame, formats, links, tuple(bars or ())) if len(frame.columns) >= 5 and not fit else {}
    wrap = bool(sized) and needs_wrap(frame, sized)
    if wrap:
        sized = content_widths(frame, formats, links, tuple(bars or ()), wrap=True)
    row = WRAP_ROW if wrap else 35
    if wrap and height:  # callers give a height for rows of 35 px; keep the same number of rows in view
        height = 38 + row * max(1, round((height - 38) / 35))
    for place, column in enumerate(frame.columns):
        pin = place == 0  # the row's name stays in view when the table scrolls sideways
        width = "small" if len(str(column)) <= 12 else "medium"
        if column in links:
            config[column] = st.column_config.LinkColumn(column, display_text=t("Open"), width="small")
        elif pd.api.types.is_datetime64_any_dtype(frame[column]):
            config[column] = st.column_config.DateColumn(column, format="D MMM YYYY", width="medium")
        elif bars and column in bars:
            low, high = math.floor(bars[column][0]), math.ceil(bars[column][1])  # whole numbers: the bar's ends
            config[column] = st.column_config.ProgressColumn(
                column, format=(formats or {}).get(column, "%g"), min_value=low, max_value=high, width="medium")
        elif pd.api.types.is_numeric_dtype(frame[column]):
            shape = (formats or {}).get(column, "%g")
            if "%" in shape and shape != "%g":
                written[column] = shape  # each cell written by figure(): whole numbers whole, in the reader's separators
            config[column] = st.column_config.NumberColumn(
                column, format=None if column in written else shape, width=width, pinned=pin)
        else:
            longest = frame[column].astype(str).str.len().max() if len(frame) else 0
            config[column] = st.column_config.TextColumn(
                column, width="large" if longest > 26 else "medium", pinned=pin)
        if fit:
            config[column]["width"] = None
        elif column in sized:
            config[column]["width"] = sized[column]
    if any(pd.api.types.is_numeric_dtype(frame[c]) and frame[c].isna().any() for c in frame.columns):
        st.caption(t("A dash means no figure is published."))
    shown = frame
    if written:
        # The grid's own printf would write 3 as "3.0"; written cells keep their number underneath, so a click
        # on the heading still sorts them as numbers.
        shown = frame.style.format({c: (lambda v, shape=shape: figure(v, shape)) for c, shape in written.items()})
    if shade:
        tint = {"area": "rgba(37,125,224,.16)", "other": "rgba(244,114,48,.16)"}
        positions = {frame.index[i]: kind for i, kind in shade.items()}
        shown = (shown if written else frame.style).apply(
            lambda row: [f"background-color: {tint[positions[row.name]]}" if row.name in positions else ""] * len(row),
            axis=1)
    # The grid writes a missing figure as a grey "None" unless it is told what to write.
    return st.dataframe(
        shown, hide_index=True, column_config=config, width="stretch", placeholder=MISSING,
        height=height or min(38 + row * len(frame), 38 + row * 18), **({"row_height": WRAP_ROW} if wrap else {}),
        **({"key": select[0], "on_select": select[1], "selection_mode": "single-row"} if select else {}))


# How many columns of figures a phone's table shows beside the row's name: the name takes a third of the
# width and each figure a sixth, so a heading that wraps over two lines still stands over its own column.
PHONE_UNITS = 4
# The longest word, in characters, that one of those sixths holds on the narrowest phone (360 px).
UNIT_CHARS = 6


def phone_units(longest_word: int) -> int:
    """How many of ``PHONE_UNITS`` a column of figures needs so that its longest word stays whole."""
    return min(PHONE_UNITS, max(1, math.ceil(longest_word / UNIT_CHARS)))


_SIGNED_ZERO = re.compile(r"^[+\-−](?=0(?![\d.,]))")  # "+0" or "-0 %", not "-0.5"


def figure(value, shape: str) -> str:
    """One figure in a printf shape ("%.1f"), whole numbers whole and in the reader's separators; a change
    that rounds to nothing has no sign; a missing figure is a dash."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return MISSING
    return _SIGNED_ZERO.sub("", i18n.localise(shape % value))


def _phone_cell(value, column: str, formats: dict[str, str], links: tuple[str, ...]) -> str:
    """One cell of a phone table: a figure in the reader's separators, a link read "Open", or text."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return MISSING
    if column in links:
        link = str(value)
        return (f'<a href="{html.escape(link)}" target="_blank" rel="noopener">{html.escape(t("Open"))}</a>'
                if link.startswith(("http://", "https://")) else MISSING)
    if isinstance(value, (pd.Timestamp, dt.date)):
        return html.escape(i18n.day(value.date() if isinstance(value, pd.Timestamp) else value))
    if isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, bool):
        shape = formats.get(column)
        if shape and "%" in shape:
            return html.escape(figure(value, shape))
        if shape == "localized" and float(value).is_integer():
            return html.escape(i18n.number(float(value)))
        return html.escape(_number(value))
    return html.escape(str(value))


def phone_table(frame: pd.DataFrame, formats: dict[str, str] | None = None, *, shade: dict[int, str] | None = None,
                bars: dict[str, tuple[float, float]] | None = None, height: int | None = None,
                links: tuple[str, ...] = ()) -> None:
    """A table drawn to a phone's width: headings wrap, rows wrap, and nothing scrolls sideways.

    The row's name and the first columns of figures are shown; the other columns are one tap away
    under "More columns", in sets that each repeat the name. A phone cannot sort it: the page's
    caption says so (``hint``). A bar column is drawn as a bar behind the figure.
    """
    formats, bars, shade = formats or {}, bars or {}, shade or {}
    first, others = frame.columns[0], list(frame.columns[1:])
    sets, current, used = [], [], 0
    for column in others:
        longest = frame[column].astype(str).str.len().max() if len(frame) else 0
        units = 2 if (not pd.api.types.is_numeric_dtype(frame[column]) and longest > 12) else 1
        drawn = [str(column), *(html.unescape(_phone_cell(v, column, formats, links)) for v in frame[column])]
        units = max(units, phone_units(max(len(w) for text in drawn for w in re.split(r"[\s\-/\u00ad]+", text))))
        if current and used + units > PHONE_UNITS:
            sets.append(current)
            current, used = [], 0
        current.append(column)
        used += units
    if current or not sets:
        sets.append(current)
    scroll = f' style="max-height:{height}px"' if height and len(frame) > 18 else ""

    def draw(columns: list[str]) -> None:
        shown = [first, *columns]
        head = "".join(f"<th scope='col'>{html.escape(str(c))}</th>" for c in shown)
        rows = []
        for place, (_, row) in enumerate(frame.iterrows()):
            cells = []
            for c in shown:
                style = ""
                if c in bars and not pd.isna(row[c]):
                    low, high = bars[c]
                    share = 0 if high == low else max(0, min(100, 100 * (row[c] - low) / (high - low)))
                    if share >= 1:  # a bar of nothing would still leave a hairline
                        style = (f' style="background:linear-gradient(var(--bar),var(--bar)) no-repeat;'
                                 f'background-size:{share:.0f}% 100%"')
                cells.append(f"<td{style}>{_phone_cell(row[c], c, formats, links)}</td>")
            rows.append(f'<tr class="{shade.get(place, "")}">{"".join(cells)}</tr>')
        st.markdown(f'<div class="ptable"{scroll}><table><thead><tr>{head}</tr></thead>'
                    f'<tbody>{"".join(rows)}</tbody></table></div>', unsafe_allow_html=True)

    if any(pd.api.types.is_numeric_dtype(frame[c]) and frame[c].isna().any() for c in frame.columns):
        st.caption(t("A dash means no figure is published."))
    draw(sets[0])
    if len(sets) > 1:
        with st.popover(t("More columns"), width="stretch"):
            for columns in sets[1:]:
                draw(columns)


def hint(desktop: str, phone: str, **values) -> str:
    """A table's one-line instruction in the reader's language: how to sort on a computer, or how it reads on a phone."""
    return t(phone, **values) if device.phone() else t(desktop, **values)


FONT = "Inter, sans-serif"  # the page's typeface (.streamlit/config.toml), served by the app


def figures(figure: go.Figure) -> None:
    """Write a chart in the page's typeface, and its numbers in the reader's language: 1.234,5 and 30 % in Danish."""
    figure.update_layout(font_family=FONT)
    if i18n.lang() == i18n.DEFAULT:
        return
    figure.update_layout(separators=",.")
    for axis in (figure.layout.xaxis, figure.layout.yaxis):
        # "20k" is English shorthand; Danish writes the whole number, 20.000.
        if axis.exponentformat is None:
            axis.exponentformat = "none"
        if axis.ticksuffix:
            axis.ticksuffix = i18n.localise("0" + axis.ticksuffix)[1:]


def _number(value) -> str:
    """A figure for a table: whole numbers whole, otherwise at most two decimals."""
    if isinstance(value, (int, float, np.integer, np.floating)) and not pd.isna(value):
        return i18n.localise(f"{value:,.2f}".rstrip("0").rstrip("."))
    return MISSING if value is None or (not isinstance(value, str) and pd.isna(value)) else str(value)


def figure_table(figure: go.Figure) -> pd.DataFrame | None:
    """What a line or bar chart plots, as a table: one row per period or category, one column per series.

    Only named traces with data are used; a trace without a name is decoration (a range line).
    The table has the figures a reader would otherwise have to hover for.
    """
    columns = []
    for trace in figure.data:
        if trace.type not in ("scatter", "bar") or not trace.name or trace.x is None or trace.y is None:
            continue
        x, y = list(trace.x), list(trace.y)
        if not x or len(x) != len(y):
            continue
        by_category = getattr(trace, "orientation", None) == "h" or (
            isinstance(y[0], str) and not isinstance(x[0], str))
        key, value = (y, x) if by_category else (x, y)
        part = pd.Series(value, index=pd.Index(key), name=trace.name)
        columns.append(part[~part.index.duplicated()])
    if not columns:
        return None
    # One line drawn in pieces (broken at the 2024 tax reform) is one series: pieces of a name that share no
    # period are joined; only names whose pieces overlap are numbered.
    # One line drawn in pieces (broken at the 2024 tax reform) is one series: the pieces of a name that share no
    # period are joined; only a name whose pieces overlap is numbered.
    named: dict[str, list[pd.Series]] = {}
    for c in columns:
        named.setdefault(c.name, []).append(c)
    columns = []
    for name, pieces in named.items():
        index = pd.Index([]).append([p.index for p in pieces])
        if not index.duplicated().any():
            columns.append(pd.concat(pieces).sort_index().rename(name))
        else:
            columns += [p.rename(f"{name} ({k + 1})") for k, p in enumerate(pieces)] if len(pieces) > 1 else pieces
    frame = pd.concat(columns, axis=1)
    index = frame.index
    if pd.api.types.is_datetime64_any_dtype(index):
        monthly = (index.day == 1).all()
        label, frame.index = "Month" if monthly else "Date", index.strftime("%Y-%m" if monthly else "%Y-%m-%d")
        frame = frame.iloc[::-1]
    elif pd.api.types.is_numeric_dtype(index):
        label = "Year" if index.is_monotonic_increasing and index.min() > 1800 else "Value"
        frame = frame.sort_index(ascending=False) if label == "Year" else frame
    else:
        label = "Category"
    frame = frame.map(_number)
    frame.index = frame.index.map(str)
    frame.index.name = label
    return frame.reset_index()


def describe(text: str) -> None:
    """A sentence for a reader who cannot see the chart; it is not drawn."""
    st.markdown(f'<span class="sr-only">{html.escape(text)}</span>', unsafe_allow_html=True)


def _describe_chart(found: pd.DataFrame, table: bool) -> None:
    names = ", ".join(found.columns[1:])
    span = (t(", {first} to {last}", first=found.iloc[-1, 0], last=found.iloc[0, 0])
            if found.columns[0] in ("Year", "Month", "Date")
            else t(", by {count} categories", count=found.iloc[:, 0].size))
    describe(t("Chart of {names}{span}. The figures are in the table below it." if table else
               "Chart of {names}{span}. The figures are in the table on this page.", names=names, span=span))


def _table_under(found: pd.DataFrame) -> None:
    # The first heading is one of these, named in English by figure_table.
    mark("Month"), mark("Date"), mark("Year"), mark("Value"), mark("Category")
    found = found.rename(columns={found.columns[0]: t(found.columns[0])})
    with st.expander(t("Show as a table")):
        if device.phone():
            phone_table(found, height=320)
        else:
            st.dataframe(found, hide_index=True, height=min(38 + 35 * len(found), 320), placeholder=MISSING)


def chart_table(found: pd.DataFrame) -> None:
    """The description and the table that go with a chart drawn without Plotly."""
    _describe_chart(found, True)
    _table_under(found)


def plot(figure: go.Figure, height: int, *, table: bool = True, **layout) -> None:
    """Draw a chart with the page's spacing; no toolbar, and no zooming by accident.

    Every chart is also given as a table under it and described to a screen reader, from the
    figure itself, so that no chart holds figures that only a hover shows. A chart that has a
    better table of its own passes ``table=False``.
    """
    figure.update_layout(
        height=height,
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0},
        **{"margin": {"l": 0, "r": 0, "t": 8, "b": 0}, **layout},
    )
    figures(figure)
    figure.update_xaxes(fixedrange=True)
    figure.update_yaxes(fixedrange=True)
    found = figure_table(figure)
    if found is not None:
        _describe_chart(found, table)
    st.plotly_chart(figure, config={"displayModeBar": False})
    if table and found is not None:
        _table_under(found)
