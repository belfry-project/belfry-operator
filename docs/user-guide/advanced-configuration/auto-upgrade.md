# Auto upgrade

With this parameter you can influence the behavior during an operator upgrade.  
If set to `true`, the operator upgrades the instance directly.  
When the value is set to `false`, and the instance has running deployments, the operator does not update the instance.  
This can be useful when you have multiple instances which you want to upgrade step by step instead of all at once.  

| Name         | Description                        | Default |
| -------------| ---------------------------------- | ------- |
| auto_upgrade | Automatic upgrade of instances | true    |

Example configuration of `auto_upgrade` parameter

```yaml
spec:
  auto_upgrade: true
```

## Upgrade of instances without auto upgrade

There are two ways to upgrade instances which are marked with the 'auto_upgrade: false' flag.  

Changing flags:

- change the auto_upgrade flag on your AWX object to true  
- wait until the upgrade process of that instance is finished
- change the auto_upgrade flag on your AWX object back to false  

Delete a deployment:

- delete the web or the task deployment of your instance. The operator creates the instance again, with the new version, because one of them is missing:

    ```sh
    kubectl -n awx delete deployment <yourInstanceName>-web
    ```

- wait until the instance gets redeployed
