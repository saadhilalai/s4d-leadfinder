"""S4D Lead Finder.

Reads a CSV of local service businesses, checks each one's email setup
(public DNS records) and its own website (homepage, contact and about
pages only), then writes a CSV of scored leads with a plain-English
first line for each.

The tool never sends email and never visits directories such as
Google Maps or Yelp.
"""

__version__ = "1.0.0"
