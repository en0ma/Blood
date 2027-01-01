# Can the camera see the freckles?

The [attachment trial](contacts.md) checks where the freckles sit relative
to the cheeks. A different question is whether a particular camera sees
enough of each spot during the performance. Use the same wide sculpt with
and without surface binding so the underlying head geometry stays fixed.

| Loose | Surface bound |
| --- | --- |
| ![Front with buried details](reg-front.png) | ![Front with visible details](follow-front.png) |
| ![Oblique with buried details](reg-side.png) | ![Oblique with visible details](follow-side.png) |

## Replay

Run `blood build` and then
`python3 tools/test_agent_alpha.py ServeTransport.test_region_sculpt`.
The test reopens both projects and issues a read-only `observe.witnesses`
request per camera. For your own project, pass the selected camera from
[region.json](region.json) as `physical_camera`, specify `width` and
`height` of 512 and supply [visibility.json](visibility.json) as `sweep`.
Use the open scene's revision. For an animated take, replace
`physical_camera` with `camera_id`.

The six selected objects are checked at frames 0 through 48 inclusive at
24 fps. We chose eight visible pixel centres and 50% of isolated in-frame
coverage as the minimum for this test. These thresholds depend on shot
resolution and artistic intent.

## Results at 512 × 512

| Camera | Failing object-frames before binding | After binding | Smallest visible spot after binding |
| --- | ---: | ---: | ---: |
| Front | 147 of 294 | 0 of 294 | 22 pixels |
| Oblique | 147 of 294 | 0 of 294 | 11 pixels |

Objects 9, 10 and 11 disappear behind the head on all sampled frames
without binding. In the front view at frame zero, object 9 alone covers
31 pixel centres. The head blocks all 31. At pixel (181, 331) the head
is approximately 3.31 mm closer along the ray. After binding, the
smallest projected detail in the oblique view still has only 11 visible
pixel centres. Review it again if the delivery resolution changes.

## Interpreting a failure

A range `[0,48,"occluded",2]` means that object 2, the evaluated head,
was the leading blocker on every sampled frame. Inspect the subject's
`worst` frame and its witness pixel before changing the rig. In a separate
four-frame test a foreground box crosses the view, generating only
`[1,2,"occluded",1]`. The subject is visible again in frame 3.

The images above come from the earlier render trials. The measurements
use opaque geometric rays through pixel centres. Material transparency,
contrast, antialiasing, motion blur and intentional occlusion still need
visual review. The sweep identifies which frames merit that review.
