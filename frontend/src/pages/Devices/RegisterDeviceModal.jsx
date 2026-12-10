import React, { useState } from 'react';
import { X, Copy, Check } from 'lucide-react';
import { Button } from '../../components/ui/Button';
import { Input } from '../../components/ui/Input';
import { registerDevice } from '../../api/admin_iot';

export const RegisterDeviceModal = ({ isOpen, onClose, onSuccess }) => {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [createdDevice, setCreatedDevice] = useState(null);
  const [copied, setCopied] = useState(false);
  const [formData, setFormData] = useState({
    device_uid: '',
    device_type: 'PICO_W',
    firmware_version: 'v1.0'
  });

  if (!isOpen) return null;

  const handleClose = () => {
    setCreatedDevice(null);
    setCopied(false);
    setError(null);
    setFormData({ device_uid: '', device_type: 'PICO_W', firmware_version: 'v1.0' });
    onClose();
  };

  const handleCopyToken = async () => {
    if (!createdDevice?.device_token) return;
    try {
      await navigator.clipboard.writeText(createdDevice.device_token);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (_) {
      // ignore clipboard restrictions
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await registerDevice({
        device_uid: formData.device_uid.trim(),
        device_type: formData.device_type.trim(),
        firmware_version: formData.firmware_version.trim(),
      });
      setCreatedDevice(res);
      onSuccess();
    } catch (err) {
      setError(err.message || 'Failed to register device');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
      <div className="bg-surface rounded-xl shadow-xl w-full max-w-md overflow-hidden border border-border">
        <div className="flex items-center justify-between px-6 py-4 border-b border-border">
          <h2 className="text-lg font-semibold text-txt">
            {createdDevice ? 'Device Registered' : 'Register IoT Device'}
          </h2>
          <button onClick={handleClose} className="text-txt-muted hover:text-txt transition-colors">
            <X className="h-5 w-5" />
          </button>
        </div>

        {createdDevice ? (
          <div className="p-6 space-y-4">
            <p className="text-sm text-txt-muted">
              Save this <code className="font-mono text-txt">X-Device-Token</code> now — it will not be shown again. Paste it into your Pico W firmware or Simulator.
            </p>
            <div className="p-3 bg-surface-secondary border border-border rounded-lg space-y-2">
              <div className="text-xs text-txt-muted uppercase font-semibold">Device UID</div>
              <div className="font-mono text-sm text-txt font-semibold">{createdDevice.device_uid}</div>
              <div className="text-xs text-txt-muted uppercase font-semibold pt-2">X-Device-Token</div>
              <div className="flex items-center gap-2">
                <code className="flex-1 font-mono text-xs text-primary break-all bg-background p-2 rounded border border-border">
                  {createdDevice.device_token}
                </code>
                <Button type="button" variant="outline" size="small" onClick={handleCopyToken}>
                  {copied ? <Check className="h-4 w-4 text-success" /> : <Copy className="h-4 w-4" />}
                </Button>
              </div>
            </div>
            <div className="flex justify-end">
              <Button type="button" onClick={handleClose}>Done</Button>
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="p-6">
            {error && (
              <div className="mb-4 p-3 bg-error/10 border border-error/20 text-error text-sm rounded-lg">
                {error}
              </div>
            )}

            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-txt mb-1">Device UID</label>
                <Input
                  required
                  placeholder="e.g. PICO-W-02"
                  value={formData.device_uid}
                  onChange={(e) => setFormData({ ...formData, device_uid: e.target.value })}
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-txt mb-1">Device Type</label>
                <Input
                  required
                  value={formData.device_type}
                  onChange={(e) => setFormData({ ...formData, device_type: e.target.value })}
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-txt mb-1">Firmware Version</label>
                <Input
                  required
                  value={formData.firmware_version}
                  onChange={(e) => setFormData({ ...formData, firmware_version: e.target.value })}
                />
              </div>
            </div>

            <div className="mt-6 flex justify-end gap-3">
              <Button type="button" variant="outline" onClick={handleClose} disabled={loading}>
                Cancel
              </Button>
              <Button type="submit" disabled={loading}>
                {loading ? 'Registering...' : 'Register Device'}
              </Button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
};
