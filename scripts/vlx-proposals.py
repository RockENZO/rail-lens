"""Executed only by the isolated upstream interpreter. Avoid CLI detection's timing loop."""
import json
from pathlib import Path
import sys
from PIL import Image

sys.path.insert(0, str(Path.cwd()))
from vlx_seek_worker import VLXSeekWorker

image, query, proposals, device = sys.argv[1:]
worker = VLXSeekWorker('resources/VLX-Seek-1.5-10B', device=device)
with Image.open(image) as src:
    result = worker.detect(src.convert('RGB'), json.loads(proposals), query,
                           lang='en', temperature=0., max_new_tokens=256)
print(json.dumps({'answer': result['answer'], 'result_bbox_list': result['result_bbox_list']}))
