// One outer footprint for every grimoire: the whole board host (the area inside the portal's glass frame), portrait or
// landscape. No aspect letterbox, no mechanical cap, no blank top. Art may deform to it; every board's faceRect,
// patternRect, pointer mapping and hit geometry derive from this rect. AGPL-3.0-or-later.
export function boardLayout(w,h){return {left:0,top:0,width:Math.max(1,w),height:Math.max(1,h)};}

// A GLB whose front face is fw x fh model units, laid on `layout`: independent x/y scale so the face fills it, and one
// depth scale (the smaller, so relief never exceeds the face) so thickness, shadows and dents stay physical.
// mean is the geometric mean of sx and sy: the round-trip scale for isotropic things measured in model units.
export function fillScale(fw,fh,layout){
 const sx=layout.width/fw,sy=layout.height/fh;
 return {sx,sy,sz:Math.min(sx,sy),mean:Math.sqrt(sx*sy)};
}
