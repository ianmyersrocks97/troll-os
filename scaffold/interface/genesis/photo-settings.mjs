// Stage 1B limits and defaults, in one place. Every value is PROPOSED: a local
// starting point, not a measurement. Phone memory is the main unknown; the
// input limits are the first numbers to tune on a real phone.
export const PHOTO={
  status:'proposed',
  input:{
    maxBytes:40*1024*1024,   // one photo file
    maxSide:12000,           // pixels, read from the header before decoding
    maxPixels:50e6,          // 50 MP: a phone's full-size photo; decode costs about 4 bytes a pixel
    batchFiles:200,          // photos in one batch
    batchBytes:600*1024*1024 // copies held for one batch, so it can resume after a restart
  },
  output:{maxSide:8192,maxPixels:40e6},
  limits:{side:[16,8192],percent:[1,400],quality:[.5,1]},
  defaults:{fit:'long',size:1600,format:'jpeg',quality:.86,enlarge:false},
  // The rubbing mask: columns across the photo, and the brush radius in cells.
  rub:{cols:24,maxRows:48,radius:1.6},
  // Records: newest shown first, a page at a time; events kept per record.
  records:{page:25,maxEvents:1000,maxVersions:20,nameMax:80,toolNameMax:60},
  coverPx:96,
  previewDelayMs:120
}
