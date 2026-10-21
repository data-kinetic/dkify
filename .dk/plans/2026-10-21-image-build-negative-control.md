# Disposable T026 image check control

This branch starts at #818 head 6d4fc4e6 and must never merge. Append RUN false to image/Dockerfile and observe that the image job fails on that command. Then restore exactly that Dockerfile from 6d4fc4e6, leaving this plan as the only file difference, and observe the same PR’s image job pass. Retain both job/run URLs and close the PR.

The base is fix/748-artifact-fallback. No workflow, permission, pin, source code, tag or publication command changes here. No task is open during these disposable commits. Registry version digests are read before and after; no image is pushed. T026 records the evidence in the delivery branch through its task loop after the live proof completes.
