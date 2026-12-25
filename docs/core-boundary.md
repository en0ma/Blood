# Core authoring boundary

The engine exposes general-purpose modeling, scene, animation, dynamics, rendering and observation operations. External designers and agents compose these operations into arbitrary creations. Domain-specific steering and rolling helpers are removed from the core; they can be expressed in future user scripts. Generic springs, pivot transformations, angular tracks and constraints remain. No embedded brief-to-scene generator is required.

Scene edits use stable IDs and revision guards. Selection is explicit, and modeling operations should validate all inputs before mutating geometry. Examples are not core capabilities.
