"""media_engine: posters, pictures, short clips and voice lines, next to deck_engine, doc_studio and app_studio.

The rule of the package: a picture model draws the scene, never the words. Every word, figure, QR code and logo is
set as real type on top of the picture by the browser, then read back from the finished file and compared with what
was asked for. A picture that carries letters of its own is refused before any type goes on it.

Studio family (law 3): plaza.py talks to the media models of the user's own provider; everything else here is code.
"""
VERSION = "0.1.0"
