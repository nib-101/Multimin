"""Use a marker in the disposable Webmin nodes instead of a real reboot."""
import telemetry

telemetry.FILES['boot'] = '/tmp/lab-boot'
