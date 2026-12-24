# Creating a minikube cluster for testing

If you do not have an existing cluster, the Belfry operator can be deployed on a [Minikube](https://minikube.sigs.k8s.io/docs/) cluster for testing purposes. Due to different OS and hardware environments, please refer to the official Minikube documentation for further information.

```sh
minikube start --cpus=4 --memory=6g
```

Once Minikube is deployed, check that the node and the `kube-apiserver` communication work as expected.

```sh
minikube kubectl -- get nodes
minikube kubectl -- get pods -A
```

The node should be `Ready` and the pods in `kube-system` `Running`. The exact output depends on your Minikube and Kubernetes versions.

It is not required for `kubectl` to be separately installed since it comes already wrapped inside minikube. As demonstrated above, simply prefix `minikube kubectl --` before kubectl command, i.e. `kubectl get nodes` would become `minikube kubectl -- get nodes`

Let's create an alias for easier usage:

```sh
alias kubectl="minikube kubectl --"
```

Now, you can proceed with the installation of the operator and a Belfry instance. Please refer to the [Basic Install](basic-install.md) for further instructions.

!!! tip
    Once the instance has been deployed, it is accessible by running:

    ```sh
    minikube service -n awx awx-demo-service --url
    ```

Minikube has a NodePort service available out of the box, so you do not need an ingress controller to try Belfry.
