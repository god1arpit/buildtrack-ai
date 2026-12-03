import express from "express";
import { uploadPhoto, getPhotos, deletePhoto } from "../controllers/photoController.js";
import { protect, authorize } from "../middleware/auth.js";
import { upload } from "../middleware/upload.js";

const router = express.Router();

router.route("/")
  .get(protect, getPhotos)
  // The supervisor page posts the file as the "photo" form field; accept either
  // name so older clients that still send "image" keep working.
  .post(protect, authorize("builder", "supervisor"), upload.fields([{ name: "photo", maxCount: 1 }, { name: "image", maxCount: 1 }]), uploadPhoto);

router.delete("/:id", protect, authorize("builder", "supervisor"), deletePhoto);

export default router;
