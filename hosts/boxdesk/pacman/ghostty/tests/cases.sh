#!/usr/bin/env bash
# The lines the Arabic render test draws, run inside Ghostty by render-test.sh. Each case is one
# row with a blank row after it, so a letter's tail never touches the next case. check.py reads
# them back in this order; expected.txt names them.
#
# The Arabic words have no dots (محمد, سلام, عام, عالم), so every separate piece of ink is a
# group of joined letters: محمد joins into one piece; سلام into two (سلا and م, because ا never
# joins the letter after it); عام into two (عا and م).
set -u
row() { printf '%b\n\n' "$1"; }

row '█        █'                          # grid: two blocks nine cells apart give the cell size
row 'hello'                               # LTR control: five letters, left to right
row 'محمد'                                # one word joins into one piece
row 'سلام'                                # two pieces, read right to left: سلا right, م left
row 'محمد سلام'                           # word order: محمد is the rightmost word
row 'abc سلام محمد xyz'                   # Arabic inside English: the Arabic run is reversed
row 'عام 2026'                            # digits stay left to right, on the left of an Arabic line
row '\e[1mمح\e[0mمد'                      # joining survives a style change in the middle of a word
row 'سلام │ محمد'                         # herdr pane border: each side keeps its own text
row 'عالم م\e[31mحم\e[0mد'                 # a colour change in the middle of a word keeps it joined

: >"${CASES_DONE:-/dev/null}"
sleep 600
