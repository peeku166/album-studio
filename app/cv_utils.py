import cv2
import numpy as np
from PIL import Image

def find_slots_fallback_cv(rgba_image: Image.Image) -> list:
    """
    Use OpenCV to find rectangular placeholders in a flat image.
    Returns a list of dicts: {"bbox": (x, y, w, h), "contour": np.ndarray}
    """
    img_cv = np.array(rgba_image)
    gray = cv2.cvtColor(img_cv, cv2.COLOR_RGBA2GRAY)
    
    edges = cv2.Canny(gray, 50, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    
    slots = []
    height, width = gray.shape
    min_area = (width * height) * 0.05  # At least 5% of the image
    
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area > min_area:
            epsilon = 0.02 * cv2.arcLength(cnt, True)
            approx = cv2.approxPolyDP(cnt, epsilon, True)
            
            if len(approx) == 4:
                x, y, w, h = cv2.boundingRect(approx)
                if w > width * 0.95 and h > height * 0.95:
                    continue
                    
                duplicate = False
                for s in slots:
                    sx, sy, sw, sh = s["bbox"]
                    if abs(x-sx) < 20 and abs(y-sy) < 20 and abs(w-sw) < 20 and abs(h-sh) < 20:
                        duplicate = True
                        break
                
                if not duplicate:
                    slots.append({
                        "bbox": (x, y, w, h),
                        "contour": approx
                    })
    return slots

def smart_punch_holes(rgba_image: Image.Image, slots_info: list) -> Image.Image:
    """
    Smartly punches transparent holes in the image's alpha channel.
    """
    img_cv = np.array(rgba_image)
    
    # We will modify the alpha channel
    if img_cv.shape[2] == 4:
        b, g, r, a = cv2.split(img_cv)
    else:
        b, g, r = cv2.split(img_cv)
        a = np.ones_like(b) * 255
        
    for slot in slots_info:
        if slot.get("contour") is not None:
            cv2.drawContours(a, [slot["contour"]], -1, 0, -1)
        else:
            x, y, w, h = slot.get("bbox", (slot["x"], slot["y"], slot["w"], slot["h"]))
            # Ensure bounds are within image
            y1, y2 = max(0, y), min(img_cv.shape[0], y+h)
            x1, x2 = max(0, x), min(img_cv.shape[1], x+w)
            
            if y2 <= y1 or x2 <= x1:
                continue
                
            roi = img_cv[y1:y2, x1:x2, :3]
            roi_a = a[y1:y2, x1:x2]
            
            # Resize ROI to a smaller fixed size (e.g. 200x200) to massively speed up np.unique
            # We use INTER_NEAREST to avoid creating new interpolated colors
            small_roi = cv2.resize(roi, (min(w, 200), min(h, 200)), interpolation=cv2.INTER_NEAREST)
            pixels = small_roi.reshape(-1, 3)
            # Convert to contiguous array for np.unique
            pixels = np.ascontiguousarray(pixels)
            colors, counts = np.unique(pixels, axis=0, return_counts=True)
            if len(colors) > 0:
                dominant_color = colors[np.argmax(counts)]
                
                lower = np.clip(dominant_color.astype(int) - 15, 0, 255).astype(np.uint8)
                upper = np.clip(dominant_color.astype(int) + 15, 0, 255).astype(np.uint8)
                
                color_mask = cv2.inRange(roi, lower, upper)
                
                kernel = np.ones((3,3), np.uint8)
                color_mask = cv2.morphologyEx(color_mask, cv2.MORPH_OPEN, kernel)
                
                roi_a[color_mask == 255] = 0
                
    result = cv2.merge((b, g, r, a))
    return Image.fromarray(result)
