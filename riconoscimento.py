"""Small CPU-only visual matcher. Only RGB screen crops are processed."""
import base64
from lingua import tr
import numpy as np


def read_ppm(data):
    a,b,c,pixels = data.split(b"\n", 3)
    if a != b"P6" or c != b"255":
        raise ValueError(tr('Formato PPM non valido'))
    w,h = map(int,b.split())
    return np.frombuffer(pixels, dtype=np.uint8).reshape(h,w,3)


def write_ppm(rgb):
    h,w,_ = rgb.shape
    return f"P6\n{w} {h}\n255\n".encode() + rgb.tobytes()


def gray(rgb):
    # Integer luminance, then float for correlation; no GPU or game data.
    return ((rgb[:,:,0].astype(np.uint16)*77 +
             rgb[:,:,1].astype(np.uint16)*150 +
             rgb[:,:,2].astype(np.uint16)*29) >> 8).astype(np.float32)


def encode_icon(rgb):
    return base64.b64encode(rgb.tobytes()).decode("ascii")


def decode_icon(value, width, height):
    raw = base64.b64decode(value, validate=True)
    return np.frombuffer(raw, dtype=np.uint8).reshape(height,width,3)


def hue_classes(rgb):
    """Hue classes only for reasonably saturated, visible pixels."""
    a=rgb.astype(np.float32)
    r,g,b=np.moveaxis(a,-1,0)
    hi=a.max(axis=-1)
    lo=a.min(axis=-1)
    delta=hi-lo
    safe=np.maximum(delta,1)
    hue=np.where(hi==r,(g-b)/safe,np.where(hi==g,2+(b-r)/safe,4+(r-g)/safe))
    hue=(hue%6)
    return hue, (delta>=28)&(delta>=.32*hi)&(hi>=48)


def hue_distance(a,b):
    return np.abs((a-b+3)%6-3)


def border_model(rgb, narrow=False):
    """Infer a recurring saturated border hue, or return None for uncertain crops."""
    h,w,_=rgb.shape
    yy,xx=np.indices((h,w))
    # Top and both sides; do not sample the numeric counter.
    edge=.05 if narrow else .15
    sides=[(yy<max(2,round(h*edge)))&(xx>=w*.12)&(xx<w*.88),
           (xx<max(2,round(w*edge)))&(yy>=h*.12)&(yy<h*.72),
           (xx>=w-max(2,round(w*edge)))&(yy>=h*.12)&(yy<h*.72)]
    mask=sides[0]|sides[1]|sides[2]
    hue,valid=hue_classes(rgb)
    eligible=mask&valid
    if eligible.sum()<10:
        return None
    # Candidate centers cover all hues, even when a hue straddles a bin edge.
    centers=np.arange(0,6,.25)
    counts=[int((eligible&(hue_distance(hue,c)<.42)).sum()) for c in centers]
    center=float(centers[int(np.argmax(counts))])
    chosen=eligible&(hue_distance(hue,center)<.42)
    if chosen.sum()<.5*eligible.sum() or chosen.sum()<.16*mask.sum():
        return None
    if sum(int((chosen&side).sum())>=max(3,.13*int(side.sum())) for side in sides)<2:
        return None
    ys,xs=np.where(chosen)
    if len(xs)>120:
        idx=np.linspace(0,len(xs)-1,120).astype(int)
        ys,xs=ys[idx],xs[idx]
    return center,ys,xs


def border_matches(rgb, model):
    if model is None:
        return True
    hue,ys,xs=model
    hues,valid=hue_classes(rgb)
    # A one-pixel wiggle tolerates imperfect alignment of the capture.
    h,w=valid.shape
    matches=np.zeros(len(xs),dtype=bool)
    for dy in (-1,0,1):
        for dx in (-1,0,1):
            y=np.clip(ys+dy,0,h-1)
            x=np.clip(xs+dx,0,w-1)
            matches |= valid[y,x] & (hue_distance(hues[y,x],hue)<.6)
    return matches.mean()>=.55


class Template:
    def __init__(self, rgb):
        self.h,self.w,_ = rgb.shape
        # Central art, avoid the colored edge and lower counters.
        xs = np.unique(np.rint(np.linspace(self.w*.19, self.w*.81, 8)).astype(int))
        ys = np.unique(np.rint(np.linspace(self.h*.16, self.h*.66, 7)).astype(int))
        self.offsets = [(int(x),int(y)) for y in ys for x in xs]
        g = gray(rgb)
        vals = np.array([g[y,x] for x,y in self.offsets],np.float32)
        centered = vals-vals.mean()
        norm = np.linalg.norm(centered)
        if norm < 20:
            raise ValueError(tr('Icona troppo uniforme: seleziona il simbolo intero'))
        self.vector = centered / norm
        self.border = border_model(rgb)
        # Second, dense comparison of the central art, above the counter.
        self.inner=(slice(max(1,round(self.h*.14)),max(2,round(self.h*.72))),
                    slice(max(1,round(self.w*.14)),max(2,round(self.w*.86))))
        self.dense=gray(rgb)[self.inner].copy().ravel()
        self.dense-=self.dense.mean()
        norm=np.linalg.norm(self.dense)
        self.dense=self.dense/max(float(norm),1.0)
        base=rgb[self.inner].astype(np.float32)
        hue,valid=hue_classes(base)
        self.art_hue=hue
        self.art_color=valid&(base.max(axis=-1)>75)

    def scores(self, g, step=2):
        H,W = g.shape
        nx,ny = W-self.w+1,H-self.h+1
        if nx < 1 or ny < 1:
            return np.empty((0,0),np.float32)
        shape = ((ny+step-1)//step,(nx+step-1)//step)
        s = np.zeros(shape,np.float32)
        ss = np.zeros_like(s)
        dot = np.zeros_like(s)
        for (x,y),v in zip(self.offsets,self.vector):
            values = g[y:y+ny:step,x:x+nx:step]
            s += values
            ss += values*values
            dot += values*v
        var = ss-s*s/len(self.offsets)
        valid = var > 400
        result = np.full(shape,-1,np.float32)
        np.divide(dot, np.sqrt(np.maximum(var,1)), out=result, where=valid)
        return result

    def exact_score(self, g, x, y):
        vals = np.array([g[y+dy,x+dx] for dx,dy in self.offsets],np.float32)
        vals -= vals.mean()
        norm = np.linalg.norm(vals)
        return float(np.dot(vals,self.vector)/norm) if norm > 20 else -1.0

    def verify(self,rgb,g,x,y,sparse):
        crop=rgb[y:y+self.h,x:x+self.w]
        if not border_matches(crop,self.border):
            return None
        values=g[y:y+self.h,x:x+self.w][self.inner].copy().ravel()
        values-=values.mean()
        norm=np.linalg.norm(values)
        dense=float(np.dot(values,self.dense)/norm) if norm>20 else -1
        if dense<.62:
            return None
        # The color of bright glyph pixels helps with symbols of similar shape.
        # Avoid forcing a color test for mainly monochrome glyphs.
        if self.art_color.sum()>=max(10,.12*self.art_color.size):
            hue,valid=hue_classes(crop[self.inner])
            agreement=(valid&(hue_distance(hue,self.art_hue)<.8))[self.art_color].mean()
            if agreement<.32:
                return None
        return .45*sparse+.55*dense

    def candidates(self,g,rgb):
        stride=1
        scores=self.scores(g,stride)
        if not scores.size:
            return []
        H,W=g.shape
        results=[]
        # Verify several distinct positions, including lower-ranked candidates
        # when their grayscale icon looks like a different-colored buff.
        for _ in range(5):
            iy,ix=np.unravel_index(scores.argmax(), scores.shape)
            if scores[iy,ix] < .40:
                break
            x0,y0=int(ix)*stride,int(iy)*stride
            best=(-1.0,x0,y0)
            for y in range(max(0,y0-2),min(H-self.h,y0+2)+1):
                for x in range(max(0,x0-2),min(W-self.w,x0+2)+1):
                    score=self.exact_score(g,x,y)
                    if score>best[0]:
                        best=(score,x,y)
            score,x,y=best
            verified=self.verify(rgb,g,x,y,score)
            if verified is not None:
                results.append((verified,x,y))
            rx=max(2,self.w//(stride*2))
            ry=max(2,self.h//(stride*2))
            scores[max(0,iy-ry):iy+ry+1,max(0,ix-rx):ix+rx+1]=-1
        return sorted(results,reverse=True)



def gradients(g):
    """Signed local edge direction, insensitive to uniform translucent tint."""
    gx=np.zeros_like(g)
    gy=np.zeros_like(g)
    gx[:,1:-1]=g[:,2:]-g[:,:-2]
    gy[1:-1,:]=g[2:,:]-g[:-2,:]
    magnitude=np.hypot(gx,gy)
    scale=np.maximum(magnitude,7)
    return gx/scale,gy/scale,magnitude


class AnimatedTemplate:
    """Compare the glyph's geometry rather than its changing fill color."""
    def __init__(self,rgb,tolerant=False,border=None):
        self.h,self.w,_=rgb.shape
        self.border=border if border is not None else border_model(rgb,narrow=True)
        self.minimum=(.56 if tolerant else .67) if self.border is not None else (.65 if tolerant else .74)
        gx,gy,mag=gradients(gray(rgb))
        mask=np.zeros(mag.shape,bool)
        mask[max(2,round(self.h*.16)):min(self.h-2,round(self.h*.70)),
             max(2,round(self.w*.16)):min(self.w-2,round(self.w*.84))]=True
        # Ignore the lower-right numeric overlay, including a one-pixel
        # margin for the gradient stencil and the counter's shadow.
        # Keep the lower-left glyph so the search still uses its full height.
        mask[max(2,round(self.h*.50)-1):,max(2,round(self.w*.43)-1):]=False
        strength=mag[mask]
        cutoff=max(12,float(np.percentile(strength,65)))
        ys,xs=np.where(mask&(mag>=cutoff))
        if len(xs)<12:
            raise ValueError(tr('Simbolo animato troppo uniforme'))
        self.ys,self.xs=ys,xs
        self.dx,self.dy=gx[ys,xs],gy[ys,xs]
        # Spread the initial search over strong contours, not counters or borders.
        picks=np.linspace(0,len(xs)-1,min(48,len(xs))).astype(int)
        self.sparse=list(zip(ys[picks],xs[picks],self.dx[picks],self.dy[picks]))

    def candidates(self,g,rgb,field=None):
        gx,gy,_=field if field is not None else gradients(g)
        H,W=g.shape
        nx,ny=W-self.w+1,H-self.h+1
        if nx<1 or ny<1:
            return []
        scores=np.zeros((ny,nx),np.float32)
        for y,x,dx,dy in self.sparse:
            scores+=gx[y:y+ny,x:x+nx]*dx+gy[y:y+ny,x:x+nx]*dy
        scores/=len(self.sparse)
        results=[]
        for _ in range(8):
            iy,ix=np.unravel_index(scores.argmax(),scores.shape)
            if scores[iy,ix]<self.minimum-.20:
                break
            best=(-1.,int(ix),int(iy))
            for y in range(max(0,iy-2),min(ny-1,iy+2)+1):
                for x in range(max(0,ix-2),min(nx-1,ix+2)+1):
                    dense=float(np.mean(gx[y+self.ys,x+self.xs]*self.dx+
                                        gy[y+self.ys,x+self.xs]*self.dy))
                    if dense>best[0]:
                        best=(dense,x,y)
            dense,x,y=best
            if dense>=self.minimum-.045 and border_matches(rgb[y:y+self.h,x:x+self.w],self.border):
                results.append((dense,x,y))
            rx,ry=max(2,self.w//2),max(2,self.h//2)
            scores[max(0,iy-ry):iy+ry+1,max(0,ix-rx):ix+rx+1]=-1
        return sorted(results,reverse=True)


def overlaps(a,b):
    x,y,w,h=a
    X,Y,W,H=b
    overlap=max(0,min(x+w,X+W)-max(x,X))*max(0,min(y+h,Y+H)-max(y,Y))
    return overlap > .35*min(w*h,W*H)


def match_icons(rgb, templates, threshold=.78):
    """One result per icon. Each slot accepts one template or a small group."""
    g=gray(rgb)
    results=[None]*len(templates)
    proposals=[]
    field=None
    for i,group in enumerate(templates):
        group=group if isinstance(group,(list,tuple)) else [group]
        ranked=[]
        for t in group:
            if isinstance(t,AnimatedTemplate):
                if field is None:
                    field=gradients(g)
                minimum=t.minimum
                candidates=t.candidates(g,rgb,field)
            else:
                minimum=threshold-.035 if t.border is not None else threshold
                candidates=t.candidates(g,rgb)
            for score,x,y in candidates:
                if score>=minimum-.045:
                    ranked.append((score,(x,y,t.w,t.h),minimum))
        # Several reference images can match the SAME location. Count it once.
        distinct=[]
        for score,box,minimum in sorted(ranked,reverse=True):
            if not any(overlaps(box,b) for _,b,_ in distinct):
                distinct.append((score,box,minimum))
        if not distinct or distinct[0][0]<distinct[0][2]:
            continue
        if len(distinct)>1 and distinct[0][0]-distinct[1][0]<.045:
            continue
        score,box,_=distinct[0]
        proposals.append((score,i,box))
    accepted=[]
    for score,i,box in sorted(proposals,reverse=True):
        if any(overlaps(box,other) for other in accepted):
            continue
        accepted.append(box)
        results[i]=box
    return results
