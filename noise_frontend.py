"""Conservative stationary-noise suppression for short speech commands (16 kHz)."""
import numpy as np
from scipy.signal import stft, istft
from scipy.ndimage import uniform_filter

def enhance(x):
    # Skip clean speech. Do not use any reference, command name or SNR label.
    if len(x)<4800:return x
    _,_,z=stft(x,16000,nperseg=512,noverlap=384)
    power=np.abs(z)**2
    energy=power.sum(axis=0)
    if np.quantile(energy,.2)<.018*np.quantile(energy,.9):return x
    # Per-bin background estimated from the quiet time quantile. Smooth gain
    # across neighboring frames to reduce isolated residual tones.
    floor=np.quantile(power[:,1:-1],.20,axis=1,keepdims=True)/.22314
    local=uniform_filter(power,size=(3,5),mode="nearest")
    noise=uniform_filter(floor,size=(3,1),mode="nearest")+1e-12
    ratio=np.maximum(local/noise-1.25,0.)
    gain=uniform_filter(.10+.90*ratio/(ratio+1.8),size=(3,3))
    _,audio=istft(z*gain.astype(np.float32),16000,nperseg=512,noverlap=384)
    return np.ascontiguousarray(audio[:len(x)],dtype=np.float32)
