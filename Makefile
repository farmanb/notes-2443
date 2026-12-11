# Web versions of the notes: html/dayNN.html, built from each day's tex/notes.tex.
.PHONY: html
html:
	python3 tex2html.py [0-9][0-9]-*/
