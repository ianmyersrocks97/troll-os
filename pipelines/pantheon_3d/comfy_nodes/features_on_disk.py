"""Pixal3D keeps about 10 GB of picture features in memory from the first stage to the last. On a day when others fill the PC's memory they go to a
file instead: Windows does not count a mapped file as memory used, and what is needed is still read at memory speed. The numbers stay the same."""
import os
import uuid

import torch


def to_file(tensor, folder):
    path = os.path.join(folder, f"features-{uuid.uuid4().hex}.bin")
    there = torch.from_file(path, shared=True, size=tensor.numel(), dtype=tensor.dtype).reshape(tensor.shape)
    return there.copy_(tensor)


class PantheonFeaturesOnDisk:
    RETURN_TYPES = ("CONDITIONING", "CONDITIONING")
    FUNCTION = "move"
    CATEGORY = "pantheon"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"positive": ("CONDITIONING",), "negative": ("CONDITIONING",)}}

    def move(self, positive, negative):
        import folder_paths
        folder = folder_paths.get_temp_directory()          # the engine empties it when it starts
        os.makedirs(folder, exist_ok=True)
        for stage in positive[0][1]["proj_feat_pack"]["stages"].values():       # shared by both, and changed in place: a copy would keep the originals alive
            if stage["feature_map_hr"] is not None and stage["feature_map_hr"].device.type == "cpu":
                stage["feature_map_hr"] = to_file(stage["feature_map_hr"], folder)
        return positive, negative


NODE_CLASS_MAPPINGS = {"PantheonFeaturesOnDisk": PantheonFeaturesOnDisk}
