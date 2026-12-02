NAME=notes
FIGURES=$(wildcard ../prefig/*.xml)
FIGURE_PDFS=$(patsubst ../prefig/%.xml,../prefig/output/%.pdf,$(FIGURES))

.PHONY: $(NAME).pdf all figures clean

all: figures $(NAME).pdf

# PreFigure diagrams: ../prefig/NAME.xml -> ../prefig/output/NAME.pdf
figures: $(FIGURE_PDFS)

../prefig/output/%.pdf: ../prefig/%.xml
	cd ../prefig && prefig pdf -b $*.xml

$(NAME).pdf:
	latexmk -pdf -pdflatex="pdflatex -interaction=nonstopmode -halt-on-error" $(NAME).tex

clean:
	if [ ! -d ../pdf ]; then mkdir ../pdf; fi
	cp $(NAME).pdf ../pdf
	-rm *~
	latexmk -CA
