$ErrorActionPreference = 'Stop'

$source = @'
using System;
using System.Runtime.InteropServices;
using System.Threading;

namespace AgentBrowserAudioProbe {
    enum EDataFlow { eRender, eCapture, eAll }
    enum ERole { eConsole, eMultimedia, eCommunications }
    enum AUDCLNT_SHAREMODE { Shared, Exclusive }

    [Flags]
    enum CLSCTX : uint { ALL = 23 }

    [StructLayout(LayoutKind.Sequential)]
    struct WAVEFORMATEX {
        public ushort wFormatTag;
        public ushort nChannels;
        public uint nSamplesPerSec;
        public uint nAvgBytesPerSec;
        public ushort nBlockAlign;
        public ushort wBitsPerSample;
        public ushort cbSize;
    }

    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
    class MMDeviceEnumeratorComObject { }

    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMMDeviceEnumerator {
        int EnumAudioEndpoints(EDataFlow dataFlow, uint stateMask, out IntPtr devices);
        int GetDefaultAudioEndpoint(EDataFlow dataFlow, ERole role, out IMMDevice endpoint);
    }

    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMMDevice {
        [PreserveSig] int Activate(ref Guid iid, CLSCTX clsctx, IntPtr activationParams, [MarshalAs(UnmanagedType.IUnknown)] out object iface);
        int OpenPropertyStore(uint access, out IntPtr properties);
        int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
        int GetState(out uint state);
    }

    [ComImport, Guid("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioClient {
        [PreserveSig] int Initialize(AUDCLNT_SHAREMODE shareMode, uint streamFlags, long bufferDuration, long periodicity, IntPtr format, ref Guid sessionGuid);
        int GetBufferSize(out uint frames);
        int GetStreamLatency(out long latency);
        int GetCurrentPadding(out uint padding);
        int IsFormatSupported(AUDCLNT_SHAREMODE shareMode, IntPtr format, out IntPtr closestMatch);
        int GetMixFormat(out IntPtr format);
        int GetDevicePeriod(out long defaultPeriod, out long minimumPeriod);
        [PreserveSig] int Start();
        [PreserveSig] int Stop();
        int Reset();
        int SetEventHandle(IntPtr eventHandle);
        [PreserveSig] int GetService(ref Guid iid, [MarshalAs(UnmanagedType.IUnknown)] out object service);
    }

    [ComImport, Guid("F294ACFC-3146-4483-A7BF-ADDCA7C260E2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAudioRenderClient {
        [PreserveSig] int GetBuffer(uint framesRequested, out IntPtr data);
        [PreserveSig] int ReleaseBuffer(uint framesWritten, uint flags);
    }

    public static class Probe {
        static void Check(int hr) {
            if (hr < 0) Marshal.ThrowExceptionForHR(hr);
        }

        public static string Run() {
            IMMDeviceEnumerator enumerator = (IMMDeviceEnumerator)(new MMDeviceEnumeratorComObject());
            IMMDevice device;
            Check(enumerator.GetDefaultAudioEndpoint(EDataFlow.eRender, ERole.eMultimedia, out device));

            Guid audioClientGuid = new Guid("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2");
            object audioClientObject;
            Check(device.Activate(ref audioClientGuid, CLSCTX.ALL, IntPtr.Zero, out audioClientObject));
            IAudioClient client = (IAudioClient)audioClientObject;

            IntPtr formatPtr;
            Check(client.GetMixFormat(out formatPtr));
            WAVEFORMATEX format = Marshal.PtrToStructure<WAVEFORMATEX>(formatPtr);
            Guid session = Guid.Empty;
            Check(client.Initialize(AUDCLNT_SHAREMODE.Shared, 0, 10000000, 0, formatPtr, ref session));
            Marshal.FreeCoTaskMem(formatPtr);

            uint frames;
            Check(client.GetBufferSize(out frames));
            Guid renderGuid = new Guid("F294ACFC-3146-4483-A7BF-ADDCA7C260E2");
            object renderObject;
            Check(client.GetService(ref renderGuid, out renderObject));
            IAudioRenderClient render = (IAudioRenderClient)renderObject;

            IntPtr data;
            Check(render.GetBuffer(frames, out data));
            Check(render.ReleaseBuffer(frames, 0x2));
            uint before;
            Check(client.GetCurrentPadding(out before));
            Check(client.Start());

            int elapsed = 0;
            uint after = before;
            while (elapsed < 3000 && after > 0) {
                Thread.Sleep(100);
                elapsed += 100;
                Check(client.GetCurrentPadding(out after));
            }
            Check(client.Stop());

            double expectedMs = format.nSamplesPerSec == 0 ? 0 : frames * 1000.0 / format.nSamplesPerSec;
            double ratio = expectedMs == 0 ? 0 : elapsed / expectedMs;
            string classification = ratio <= 1.25 ? "normal" : (ratio <= 1.60 ? "slow" : "severely_slow");
            return String.Format(
                "SampleRateHz={0}\nBufferFrames={1}\nExpectedDrainMs={2:F0}\nObservedDrainMs={3}\nDrainRatio={4:F2}\nClassification={5}",
                format.nSamplesPerSec, frames, expectedMs, elapsed, ratio, classification);
        }
    }
}
'@

Add-Type -TypeDefinition $source -Language CSharp
[AgentBrowserAudioProbe.Probe]::Run()

