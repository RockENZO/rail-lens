"""Executed only by the isolated upstream interpreter. Avoid CLI detection's timing loop."""
import json
from pathlib import Path
import sys
from PIL import Image

sys.path.insert(0, str(Path.cwd()))
from vlx_seek_worker import VLXSeekWorker

image, query, proposals, device = sys.argv[1:]
boxes=json.loads(proposals)
with Image.open(image) as src:
    if not boxes:
        from inference import load_wedetect_proposals, DEFAULT_DETECTOR_CHECKPOINT
        boxes=load_wedetect_proposals(src.convert('RGB'),DEFAULT_DETECTOR_CHECKPOINT,device=device)
    worker = VLXSeekWorker('resources/VLX-Seek-1.5-10B', device=device)
    result = worker.detect(src.convert('RGB'), boxes, query,
                           lang='en', temperature=0., max_new_tokens=256)
print(json.dumps({'answer': result['answer'], 'result_bbox_list': result['result_bbox_list']}))
