import logging
import re

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


def get_clarksea_index(sb):
    sb.open("https://sin.clarksons.net/")
    source = sb.get_page_source()
    soup = BeautifulSoup(source, "html.parser")
    a_tag = soup.find(lambda x: x.name == 'a' and 'ClarkSea Index' in x.get_text())
    return int(re.sub(r'[^\d]', '', a_tag.find('b').text))
