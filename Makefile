# Web versions of the notes: html/dayNN.html, built from each day's tex/notes.tex.
# html/ is build output and is not tracked; 'make deploy' publishes it to the
# gh-pages branch, which GitHub Pages serves.
.PHONY: html deploy clean

html:
	mkdir -p html
	cp web/ink.js web/ink.css html/
	python3 tex2html.py [0-9][0-9]-*/

deploy: clean html
	ghp-import --no-jekyll --no-history --force --push \
	  --message "Deploy the notes" html

clean:
	rm -rf html
